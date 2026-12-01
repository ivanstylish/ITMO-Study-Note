#!/usr/bin/env python3
"""Reproduce the graph workload and retain every measurement."""

import argparse
import csv
import hashlib
import os
from pathlib import Path
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time


MODES = ("libc", "direct", "vtpc")
CASES = (
    ("seq-large-read", "graph-seq.bin", 1, False),
    ("rand-large-read", "graph-rand.bin", 1, False),
    ("rand-small-repeat", "graph-small.bin", 4, False),
    ("seq-large-write", "graph-seq.bin", 1, True),
    ("rand-small-write", "graph-small.bin", 1, True),
)


def create_graph(directory, name, size, topology, log):
    path = directory / name
    subprocess.run(
        [sys.executable, str(Path(__file__).with_name("graphgen.py")),
         "-s", size, "--seed", "427", "--topology", topology,
         "-b", "0.5", "--min-step-pages", "2", "--verify", "-o", str(path)],
        check=True, stdout=log, stderr=subprocess.STDOUT,
    )
    return path


def run_once(build, directory, mode, source, passes, writing, state, env):
    path = directory / "input.bin"
    shutil.copyfile(source, path)
    with path.open("r+b") as handle:
        os.fsync(handle.fileno())
        if state == "warm":
            while handle.read(1024 * 1024):
                pass
        else:
            os.posix_fadvise(handle.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)

    exe = "graph_traverse_vtpc" if mode == "vtpc" else "graph_traverse"
    cmd = [str(build / "benchmark" / exe)]
    if writing:
        cmd.append("--write")
    if mode == "direct":
        cmd.append("--no-cache")
    cmd.extend((str(passes), str(path)))

    started = time.perf_counter_ns()
    run = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if run.returncode != 0:
        raise RuntimeError(f"{cmd} exited {run.returncode}\n{run.stderr}")
    if writing:
        # Same file-data durability boundary for all three modes.
        with path.open("r+b") as handle:
            os.fsync(handle.fileno())
    seconds = (time.perf_counter_ns() - started) / 1e9

    visits = tuple(map(int, re.findall(r"OK \((\d+) nodes processed\)", run.stderr)))
    expected_nodes = (source.stat().st_size - 40) // 24
    if visits != (expected_nodes,) * passes:
        raise RuntimeError(f"unexpected visited vertices: {visits}\n{run.stderr}")
    processed = 40 * passes + sum(visits) * (32 if writing else 24)
    checksum = hashlib.sha256(path.read_bytes()).hexdigest()
    if not writing and checksum != hashlib.sha256(source.read_bytes()).hexdigest():
        raise RuntimeError("read-only workload changed its input")
    row = {
        "visits": sum(visits), "file_bytes": source.stat().st_size,
        "processed_bytes": processed, "seconds": seconds,
        "mib_per_second": processed / (1024**2 * seconds), "sha256": checksum,
        "hits": "", "misses": "", "evictions": "", "writebacks": "", "hit_pct": "",
    }
    if mode == "vtpc":
        match = re.search(r"^VTPC_STATS (\d+) (\d+) (\d+) (\d+)$", run.stderr, re.M)
        if match is None:
            raise RuntimeError("VTPC run did not return its counters")
        hits, misses, evicts, writebacks = map(int, match.groups())
        row.update(hits=hits, misses=misses, evictions=evicts, writebacks=writebacks,
                   hit_pct=100 * hits / (hits + misses) if hits + misses else "")
    return row, run.stderr


def summarize(rows, output):
    summary = []
    for name, *_ in CASES:
        for state in ("warm", "cold-advised"):
            baseline = None
            for mode in MODES:
                group = [r for r in rows if (r["case"], r["state"], r["mode"])
                         == (name, state, mode)]
                if not group:
                    continue
                seconds = [r["seconds"] for r in group]
                median = statistics.median(seconds)
                if mode == "libc":
                    baseline = median
                summary.append({
                    "case": name, "state": state, "mode": mode, "n": len(group),
                    "mean_ms": statistics.mean(seconds) * 1000,
                    "median_ms": median * 1000,
                    "stdev_ms": statistics.stdev(seconds) * 1000 if len(group) > 1 else "",
                    "median_mib_s": statistics.median(r["mib_per_second"] for r in group),
                    "speedup_vs_libc": baseline / median,
                    "hit_pct": group[0]["hit_pct"],
                    "hits": group[0]["hits"], "misses": group[0]["misses"],
                    "evictions": group[0]["evictions"], "writebacks": group[0]["writebacks"],
                })
    with output.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)


def environment(work, args):
    fs = subprocess.check_output(
        ["stat", "-f", "-c", "%T", str(work)], text=True).strip()
    cpu = next((s.split(":", 1)[1].strip()
                for s in Path("/proc/cpuinfo").read_text().splitlines()
                if s.startswith("model name")), "unknown")
    cache = args.build / "CMakeCache.txt"
    if cache.is_file():
        compiler = next((line for line in cache.read_text().splitlines()
                         if line.startswith("CMAKE_C_COMPILER:")), "unknown")
    else:
        compiler = (args.build / "compiler.txt").read_text().splitlines()[0]
    return (
        f"timestamp_utc={time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}\n"
        f"system={platform.platform()}\nfilesystem={fs}\ncpu={cpu}\n"
        f"logical_cpus={os.cpu_count()}\npage_bytes={os.sysconf('SC_PAGE_SIZE')}\n"
        f"{compiler}\ncache_blocks={args.blocks}\nrepetitions={args.runs}\n"
        f"seed=427\nlarge_size={args.large_size}\nsmall_size=128K\n"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True,
                        help="new output directory on a Linux filesystem with O_DIRECT")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--blocks", type=int, default=64)
    parser.add_argument("--large-size", default="10M")
    parser.add_argument("--state", choices=("both", "warm", "cold-advised"), default="both")
    args = parser.parse_args()
    args.build = args.build.resolve()
    if sys.platform != "linux":
        parser.error("use Linux with O_DIRECT")
    if args.runs < 1 or not 1 <= args.blocks <= 4096:
        parser.error("runs must be positive and blocks must be between 1 and 4096")
    env = dict(os.environ, VTPC_CACHE_BLOCKS=str(args.blocks))
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    states = ("warm", "cold-advised") if args.state == "both" else (args.state,)
    rows = []

    with tempfile.TemporaryDirectory(dir=output) as tmp:
        work = Path(tmp)
        (output / "environment.txt").write_text(environment(work, args), encoding="utf-8")
        with (output / "graphgen.log").open("w", encoding="utf-8") as log:
            paths = {
                name: create_graph(work, name, size, topology, log)
                for name, size, topology in (
                    ("graph-seq.bin", args.large_size, "sequential"),
                    ("graph-rand.bin", args.large_size, "chain"),
                    ("graph-small.bin", "128K", "chain"),
                )
            }
        with (output / "raw.csv").open("w", newline="", encoding="utf-8") as raw, (
            output / "traversal.log"
        ).open("w", encoding="utf-8") as log:
            writer = None
            for name, source, passes, writing in CASES:
                for state in states:
                    for repetition in range(args.runs):
                        shift = repetition % len(MODES)
                        order = MODES[shift:] + MODES[:shift]
                        digest = None
                        for index, mode in enumerate(order, 1):
                            row, stderr = run_once(
                                args.build, work, mode, paths[source], passes, writing, state, env,
                            )
                            if digest is None:
                                digest = row["sha256"]
                            elif row["sha256"] != digest:
                                raise RuntimeError(f"mismatched final graph in {name}/{state}/{mode}")
                            entry = {"case": name, "state": state, "run": repetition + 1,
                                     "order": index, "mode": mode, **row}
                            rows.append(entry)
                            if writer is None:
                                writer = csv.DictWriter(raw, fieldnames=list(entry))
                                writer.writeheader()
                            writer.writerow(entry)
                            raw.flush()
                            log.write(f"{name} {state} run={repetition + 1} {mode}\n{stderr}")
                            log.flush()
                    print(f"{name} / {state}: {args.runs} matched runs per mode", flush=True)
    summarize(rows, output / "summary.csv")


if __name__ == "__main__":
    main()
