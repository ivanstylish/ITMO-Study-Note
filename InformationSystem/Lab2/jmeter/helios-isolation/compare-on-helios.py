"""Run the same Lab 2 uniqueness plan against two isolation levels."""

import argparse
import csv
import getpass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parent
PLAN = "03-uniqueness"
LEVELS = {"A": "read committed", "C": "serializable"}


def stage_runner(folder, group):
    shutil.copytree(ROOT / "runner", folder)
    jar = folder / "build" / "libs" / "city-lab2.jar"
    jar.parent.mkdir(parents=True)
    base = ROOT / "app-A.jar"
    if group == "A":
        shutil.copyfile(base, jar)
        return

    with ZipFile(base) as original, ZipFile(ROOT / "app-C-classes.zip") as patch, ZipFile(jar, "w") as output:
        replacements = set(patch.namelist())
        if not replacements or not replacements.issubset(original.namelist()):
            raise RuntimeError("The SERIALIZABLE variant does not match the baseline JAR.")
        for entry in original.infolist():
            source = patch if entry.filename in replacements else original
            output.writestr(entry, source.read(entry.filename))


def collect(folder, group, repetitions):
    runs = folder / "jmeter" / "runs"
    logs = list(runs.glob("helios-app-*/application.log"))
    summaries = sorted(runs.glob(f"l2_*/{PLAN}/database-and-http.json"))
    if len(logs) != 1 or len(summaries) != repetitions:
        raise RuntimeError(f"Group {group} did not finish all runs. See {runs}")

    log = logs[0].read_text(encoding="utf-8", errors="replace")
    levels = set(re.findall(r"LAB2_TX\|([^\r\n|]+)\|[01]", log))
    level = LEVELS[group]
    if levels != {level}:
        raise RuntimeError(f"Group {group}: expected transactions at {level}, got {sorted(levels)}. See {logs[0]}")

    print(f"\nGroup {group} verified isolation: {level.upper()}. Application log: {logs[0]}", flush=True)
    rows = []
    for path in summaries:
        result = json.loads(path.read_text(encoding="utf-8"))
        with path.with_name("results.jtl").open(newline="", encoding="utf-8-sig") as stream:
            samples = list(csv.DictReader(stream))
        codes = result["response_codes"]
        same_name = "+".join(sorted(codes.get("08.uniqueCreate", [])))
        different_coordinates = "+".join(sorted(codes.get("14.coordinateDistinct", [])))
        city_count = result["city_counts"].get(f"{result['run']}-unique-create", 0)
        rows.append((group, level.upper(), path.parent.parent.name, len(samples),
                     sum(sample["success"] == "false" for sample in samples),
                     result["http_4xx_5xx"], len(result["errors"]), same_name,
                     city_count, different_coordinates))
        print(f"HTTP and database evidence: {path}", flush=True)
    return rows, log.count("LAB2_SQLSTATE|40001")


def main():
    parser = argparse.ArgumentParser(description="Run A (READ COMMITTED), then C (SERIALIZABLE) on Helios.")
    parser.add_argument("--group", choices=("A", "C", "both"), default="both")
    database = parser.add_mutually_exclusive_group()
    database.add_argument("--school-schema", help="Preassigned test schema in the school database")
    database.add_argument("--db-port", type=int, help="Port of a private PostgreSQL SSH tunnel")
    parser.add_argument("--reuse-school-schema", action="store_true", help="Keep test rows in an existing Lab 2 schema")
    parser.add_argument("--db-user")
    parser.add_argument("--pg-bin", help="PostgreSQL server tools directory for an independent test database")
    parser.add_argument("--port", type=int, default=18092)
    parser.add_argument("--jmeter")
    parser.add_argument("--repetitions", type=int, choices=range(1, 11), default=1)
    args = parser.parse_args()
    if args.reuse_school_schema and not args.school_schema:
        parser.error("--reuse-school-schema requires --school-schema")

    arguments = ["--scenario", PLAN, "--port", str(args.port), "--repetitions", str(args.repetitions)]
    for name in ("school_schema", "db_port", "db_user", "pg_bin", "jmeter"):
        value = getattr(args, name)
        if value is not None:
            arguments.extend(("--" + name.replace("_", "-"), str(value)))
    if args.reuse_school_schema:
        arguments.append("--reuse-school-schema")
        print("The supplied schema will retain JMeter rows, including any duplicates created in group A.", flush=True)
    environment = os.environ.copy()
    if args.school_schema and not environment.get("PGPASSWORD"):
        user = args.db_user or getpass.getuser()
        password = getpass.getpass(f"School PostgreSQL password for {user}: ")
        if not password:
            parser.error("A PostgreSQL password is required")
        environment["PGPASSWORD"] = password

    results = ROOT / "results"
    results.mkdir(exist_ok=True)
    session = Path(tempfile.mkdtemp(prefix="isolation-", dir=results))
    print(f"Comparison results: {session}", flush=True)
    markdown = ["# Lab 2 isolation comparison", "",
                "| Group | Actual isolation | Run | Samples | JMeter Err | HTTP 4xx/5xx | Verification errors | Same name HTTP | Same-name rows | Different coordinates HTTP |",
                "| --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: | --- |"]
    notes = []
    failed = False
    groups = ("A", "C") if args.group == "both" else (args.group,)
    for group in groups:
        folder = session / group
        stage_runner(folder, group)
        print(f"\n=== Group {group}: {LEVELS[group].upper()} ===", flush=True)
        launcher = folder / "jmeter" / "run-helios.py"
        status = subprocess.call([sys.executable, str(launcher), *arguments], cwd=folder, env=environment)
        try:
            rows, sqlstate = collect(folder, group, args.repetitions)
        except RuntimeError as error:
            print(error, file=sys.stderr, flush=True)
            notes.append(f"- {error}")
            failed = True
            continue
        markdown.extend("| " + " | ".join(map(str, row)) + " |" for row in rows)
        notes.append(f"- {group}: SQLSTATE 40001 = {sqlstate}. Test verifier exit code = {status}.")
        if status not in (0, 1):
            failed = True

    markdown.extend(("", *notes, ""))
    report = session / "comparison.md"
    report.write_text("\n".join(markdown), encoding="utf-8")
    print("\n".join(markdown[2:]), flush=True)
    print(f"Report: {report}", flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError) as error:
        raise SystemExit(f"Comparison stopped: {error}")
