#!/usr/bin/env python3
"""Run the school suite, local regression tests, and a Direct I/O trace."""

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys


def capture(cmd, log, **kwargs):
    print(" ".join(map(str, cmd)), flush=True)
    with log.open("w", encoding="utf-8") as stream:
        subprocess.run(cmd, stdout=stream, stderr=subprocess.STDOUT, check=True, **kwargs)


def run_school(build, evidence):
    # Upstream hardcodes /tmp/a and /tmp/b. Claim only unused paths and
    # clean up only the inodes created by this run.
    owned = {}
    try:
        for path in (Path("/tmp/a"), Path("/tmp/b")):
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            try:
                owned[path] = os.fstat(fd)
            finally:
                os.close(fd)
        for name in ("test_basic", "test_seq", "test_random"):
            capture([build / "test" / name], evidence / f"{name}.log")
    finally:
        for path, initial in owned.items():
            try:
                current = path.lstat()
            except FileNotFoundError:
                continue
            if os.path.samestat(initial, current):
                path.unlink()


def check_trace(build, evidence):
    trace = evidence / "direct-io.strace"
    capture(
        ["strace", "-y", "-qq", "-e", "trace=openat,pread64,pwrite64,ftruncate,fsync",
         "-o", trace, build / "tests" / "vtpc_checks", "direct"],
        evidence / "direct-io.log", cwd=evidence,
        env=dict(os.environ, VTPC_CACHE_BLOCKS="1"),
    )
    lines = trace.read_text(encoding="utf-8").splitlines()
    file_calls = [line for line in lines if re.search(r'vtpc-check-[^/]+/a(?=[>"])', line)]
    reads = [s for s in file_calls if s.startswith("pread64(")]
    writes = [s for s in file_calls if s.startswith("pwrite64(")]
    if not (
        any(s.startswith("openat(") and "O_DIRECT" in s and " = -" not in s for s in file_calls)
        and [int(re.search(r", 4096, (\d+)\)\s+= 4096$", s)[1]) for s in reads] == [0, 4096]
        and [int(re.search(r", 4096, (\d+)\)\s+= 4096$", s)[1]) for s in writes] == [0, 8192]
        and any(s.startswith("ftruncate(") and re.search(r", 8198\)\s+= 0$", s) for s in file_calls)
        and any(s.startswith("fsync(") and re.search(r"\)\s+= 0$", s) for s in file_calls)
    ):
        raise RuntimeError(f"unexpected Direct I/O trace; see {trace}")
    with (evidence / "direct-io.log").open("a", encoding="utf-8") as stream:
        stream.write("O_DIRECT; reads=2; writes=2; aligned=4096; final EOF=8198\n")


def run_regressions(build, output):
    for name, capacity in (("api", 64), ("lru", 3), ("retry", 1), ("direct", 1)):
        capture(
            [build / "tests" / "vtpc_checks", name],
            output / f"check-{name}.log", cwd=output,
            env=dict(os.environ, VTPC_CACHE_BLOCKS=str(capacity)),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--skip-trace", action="store_true", help="skip strace for an Asan rerun")
    parser.add_argument("--no-ctest", action="store_true", help="run the same regression cases directly")
    args = parser.parse_args()
    if sys.platform != "linux":
        parser.error("use Linux with O_DIRECT")
    build = args.build.resolve()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    if args.no_ctest:
        run_regressions(build, output)
    else:
        capture(["ctest", "--test-dir", build, "--output-on-failure", "-V"], output / "ctest.log")
    run_school(build, output)
    if args.skip_trace or shutil.which("strace") is None:
        reason = "sanitizer rerun (--skip-trace)" if args.skip_trace else "strace is unavailable"
        (output / "direct-io.log").write_text(f"Trace skipped: {reason}.\n", encoding="utf-8")
        print(f"Direct I/O trace skipped: {reason}")
    else:
        check_trace(build, output)
    print(f"Checks recorded in {output}")


if __name__ == "__main__":
    main()
