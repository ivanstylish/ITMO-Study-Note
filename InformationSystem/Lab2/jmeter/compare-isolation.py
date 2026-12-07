"""Build isolated copies and compare the same conflict and uniqueness plans."""
import argparse
import collections
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.request

PROJECT = Path(__file__).resolve().parents[1]
PLAN_NAMES = ("02-conflicts", "03-uniqueness")


def build_copy(target, group):
    target.mkdir()
    for folder in ("src", "gradle"):
        shutil.copytree(PROJECT / folder, target / folder)
    for file in ("gradlew", "gradlew.bat", "build.gradle", "settings.gradle"):
        shutil.copy2(PROJECT / file, target / file)
    java = target / "src/main/java/edu/lab/city"
    service = java / "service/CityService.java"
    text = service.read_text(encoding="utf-8")
    call = "        repository.lockRegistryWrites();"
    if text.count(call) != 5:
        raise RuntimeError("Review the five registry-write transaction entry points before comparing")
    replacement = "        repository.observeExperimentTransaction();"
    if group == "B":
        replacement += "\n" + call
    text = text.replace(call, replacement)
    if group == "C":
        text = text.replace("Isolation.READ_COMMITTED", "Isolation.SERIALIZABLE")
    service.write_text(text, encoding="utf-8")
    repo = java / "repository/ObjectRepository.java"
    repo.write_text(repo.read_text(encoding="utf-8").replace("    public void lockRegistryWrites()", """
    public void observeExperimentTransaction() {
        if (!org.springframework.transaction.support.TransactionSynchronizationManager.isActualTransactionActive()) {
            throw new IllegalStateException("Expected an active business transaction");
        }
        String isolation = jdbc.queryForObject("show transaction_isolation", String.class);
        org.springframework.transaction.support.TransactionSynchronizationManager.registerSynchronization(
            new org.springframework.transaction.support.TransactionSynchronization() {
                @Override public void afterCompletion(int status) {
                    System.out.println("LAB2_TX|" + isolation + "|" + status);
                }
            });
    }

    public void lockRegistryWrites()"""), encoding="utf-8")
    advice = java / "web/ApiExceptionHandler.java"
    advice.write_text(advice.read_text(encoding="utf-8").replace("String state = sql.getSQLState();",
        'String state = sql.getSQLState();\n                if ("40001".equals(state)) System.out.println("LAB2_SQLSTATE|40001");'),
        encoding="utf-8")
    command = (["powershell.exe", "-NoProfile", "-Command", r"& .\gradlew.bat --offline bootJar; exit $LASTEXITCODE"]
               if os.name == "nt" else ["./gradlew", "--offline", "bootJar"])
    subprocess.run(command, cwd=target, check=True, timeout=180)
    return target / "build/libs/city-lab2.jar"


def await_target(process, port, schema):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    until = time.monotonic() + 60
    while process.poll() is None and time.monotonic() < until:
        try:
            with opener.open(f"http://127.0.0.1:{port}/auth/test-target", timeout=1) as response:
                data = json.load(response)
            if data == {"database": "city_lab2_test", "schema": schema, "port": 5432}:
                return
        except OSError:
            pass
        time.sleep(0.5)
    raise RuntimeError(f"Comparison app failed to start, see {schema}.log")


def run_group(config, target, group, jar, code):
    schema = f"lab2_compare_{code}_{group.lower()}"
    log = target / f"{schema}.log"
    launch = ["java", "-jar", str(jar), "--spring.profiles.active=jmeter", f"--server.port={config.port}",
              f"--spring.datasource.hikari.schema={schema}", f"--spring.flyway.default-schema={schema}",
              f"--spring.flyway.schemas={schema}"]
    before = set((PROJECT / "jmeter/runs").glob("l2_*"))
    exit_codes = {}
    with log.open("wb") as stream:
        app = subprocess.Popen(launch, cwd=PROJECT, stdout=stream, stderr=subprocess.STDOUT,
                               creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        try:
            await_target(app, config.port, schema)
            for name in PLAN_NAMES:
                command = [sys.executable, str(PROJECT / "jmeter/run.py"), "--jmeter", config.jmeter,
                           "--psql", config.psql, "--db-user", config.db_user, "--schema", schema,
                           "--port", str(config.port), "--scenario", name, "--repetitions",
                           str(config.repetitions), "--no-dashboard"]
                exit_codes[name] = subprocess.run(command, cwd=PROJECT, timeout=480).returncode
        finally:
            if app.poll() is None:
                app.terminate()
                app.wait(timeout=20)
    evidence = log.read_text(encoding="utf-8", errors="replace")
    transactions = collections.Counter(re.findall(r"LAB2_TX\|([^\r\n|]+)\|(\d)", evidence))
    runs = sorted(set((PROJECT / "jmeter/runs").glob("l2_*")) - before)
    result = dict(group=group, schema=schema, exit_codes=exit_codes,
                  transactions=[dict(isolation=level, completion={"0": "commit", "1": "rollback"}.get(state, "unknown"),
                                     count=count) for (level, state), count in sorted(transactions.items())],
                  sqlstate_40001=evidence.count("LAB2_SQLSTATE|40001"), run_folders=[p.name for p in runs])
    (target / f"{group}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result), flush=True)
    return len(runs) == 2 * config.repetitions and all(len(list(p.glob("*/database-and-http.json"))) == 1 for p in runs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jmeter", required=True)
    parser.add_argument("--psql", required=True)
    parser.add_argument("--db-user", required=True)
    parser.add_argument("--port", type=int, default=18092)
    parser.add_argument("--repetitions", type=int, default=3, choices=range(1, 11))
    config = parser.parse_args()
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", config.port)) == 0:
            parser.error("Stop the test application before starting the sequential comparison")
    code = secrets.token_hex(4)
    output = PROJECT / "jmeter/runs" / ("compare-" + code)
    output.mkdir(parents=True)
    sources = PROJECT / "build" / ("comparison-" + code)
    sources.mkdir(parents=True)
    jars = {group: build_copy(sources / group, group) for group in "ABC"}
    completed = [run_group(config, output, group, jars[group], code) for group in "ABC"]
    print(f"Comparison evidence: {output}", flush=True)
    raise SystemExit(0 if all(completed) else 1)
