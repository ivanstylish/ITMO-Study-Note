import argparse
import getpass
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
from contextlib import nullcontext
from collections import deque
from types import SimpleNamespace

from private_postgres import DATABASE, HOST, ROLE, SCHEMA, postgres_tools, temporary_database
from run import PLANS, ROOT, Session, school_schema_binding


def wait_for_application(app, config, expected, log):
    session = Session(config)
    deadline = time.monotonic() + 60
    while app.poll() is None and time.monotonic() < deadline:
        try:
            target = session.request("/auth/test-target")
        except (urllib.error.URLError, TimeoutError):
            time.sleep(0.5)
            continue
        if target != expected:
            raise RuntimeError(f"Unexpected test application target: {target}")
        return
    with log.open(encoding="utf-8", errors="replace") as stream:
        tail = "".join(deque(stream, maxlen=24)).strip()
    raise RuntimeError(f"Test application did not start. See {log}" + (f"\n{tail}" if tail else ""))


def check_school_schema(psql, user, schema, password, reuse=False):
    binding = school_schema_binding(user, schema)
    result = subprocess.check_output([
        psql, "-X", "-qAt", "-w", "-v", "ON_ERROR_STOP=1",
        "-h", "pg", "-p", "5432", "-U", user, "-d", "studs", "-c",
        f"""SELECT n.oid || ':' || CASE
          WHEN NOT has_schema_privilege(n.oid, 'USAGE')
            THEN 'denied'
          WHEN {'TRUE' if reuse else 'FALSE'} THEN CASE WHEN (
            SELECT count(*) FROM pg_class c WHERE c.relnamespace=n.oid AND c.relkind IN ('r', 'p')
              AND c.relname IN ('app_user','city','coordinates','human','import_history','revision')
          ) = 6 THEN 'ready' ELSE 'incomplete' END
          WHEN NOT has_schema_privilege(n.oid, 'CREATE') THEN 'denied'
          WHEN EXISTS (SELECT FROM pg_class WHERE relnamespace=n.oid)
            OR EXISTS (SELECT FROM pg_proc WHERE pronamespace=n.oid)
            OR EXISTS (SELECT FROM pg_type WHERE typnamespace=n.oid)
            THEN 'occupied'
          ELSE 'empty'
        END FROM pg_namespace n WHERE nspname='{schema}'""",
    ], text=True, timeout=20, env=dict(os.environ, PGPASSWORD=password, PGCONNECT_TIMEOUT="8")).strip()
    oid, _, state = result.partition(":")
    if reuse and state == "ready":
        binding.write_text(f"reuse:{oid}", encoding="ascii")
    elif state == "empty":
        binding.write_text(oid, encoding="ascii")
    elif state != "occupied" or not binding.is_file() or binding.read_text(encoding="ascii") != oid:
        raise RuntimeError(f"School schema {schema!r} is missing, inaccessible, or already contains other objects. "
                           "Use an empty pre-existing test schema or run with private PostgreSQL.")


def main():
    parser = argparse.ArgumentParser(description="Run Lab 2 JMeter scenarios on Helios.")
    parser.add_argument("--db-user", default=getpass.getuser())
    database_mode = parser.add_mutually_exclusive_group()
    database_mode.add_argument("--school-schema", help="Existing, empty school test schema on first run")
    parser.add_argument("--reuse-school-schema", action="store_true",
                        help="Allow test fixtures in an existing Lab 2 schema; skip Flyway")
    database_mode.add_argument("--db-port", type=int, help="Local port of the private PostgreSQL SSH tunnel")
    parser.add_argument("--pg-bin", help="Directory containing private PostgreSQL server tools on Helios")
    parser.add_argument("--port", type=int, default=18092)
    parser.add_argument("--scenario", choices=("all", *PLANS), default="all")
    parser.add_argument("--repetitions", type=int, choices=range(1, 11), default=1)
    parser.add_argument("--jmeter", default=shutil.which("jmeter") or str(
        Path.home() / ".local/opt/apache-jmeter-5.6.3/bin/jmeter"))
    cfg = parser.parse_args()
    if cfg.reuse_school_schema and not cfg.school_schema:
        parser.error("--reuse-school-schema requires --school-schema")
    if cfg.school_schema and (
        not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", cfg.db_user)
        or not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", cfg.school_schema)
        or cfg.school_schema.startswith("pg_") or cfg.school_schema in ("public", "information_schema")
    ):
        parser.error("Supply a valid PostgreSQL role and a dedicated school schema")
    if not 1024 <= cfg.port <= 65535:
        parser.error("Choose an unprivileged application port (1024–65535)")
    if cfg.db_port is not None and (not 1024 <= cfg.db_port <= 65535 or cfg.db_port == cfg.port):
        parser.error("Choose a private database port distinct from the application port")

    project = ROOT.parent
    jar = project / "build/libs/city-lab2.jar"
    if not jar.is_file():
        parser.error(f"Build and upload {jar}")
    jmeter = shutil.which(cfg.jmeter)
    if not jmeter:
        parser.error(f"Cannot execute JMeter at {cfg.jmeter}. Install it or pass --jmeter.")
    psql = shutil.which("psql")
    freebsd_jdk = Path("/usr/local/openjdk17")
    java = shutil.which(str(freebsd_jdk / "bin/java")) or shutil.which("java")
    if not psql or not java:
        parser.error("Helios must have psql and Java 17 available")

    with socket.socket() as listener:
        try:
            listener.bind((HOST, cfg.port))
        except OSError as error:
            raise RuntimeError(f"Cannot use HTTP port {cfg.port}. Choose --port.") from error

    runs = ROOT / "runs"
    runs.mkdir(exist_ok=True)
    log = Path(tempfile.mkdtemp(prefix="helios-app-", dir=runs)) / "application.log"
    if cfg.school_schema:
        password = os.environ.get("PGPASSWORD") or getpass.getpass(f"School PostgreSQL password for {cfg.db_user}: ")
        check_school_schema(psql, cfg.db_user, cfg.school_schema, password, cfg.reuse_school_schema)
        return run_application(cfg, jmeter, psql, java, log, "pg", 5432, "studs", cfg.db_user,
                               cfg.school_schema, password, create_schema=False)
    if cfg.db_port:
        password = getpass.getpass("Private PostgreSQL password from Windows launcher: ")
        private_db = nullcontext((cfg.db_port, password))
    else:
        tools = postgres_tools(cfg.pg_bin)
        if not tools:
            parser.error("PostgreSQL server tools are unavailable on Helios. "
                         "Start jmeter/run-jmeter-tunnel.py on Windows or specify an existing --school-schema.")
        private_db = temporary_database(tools, log.with_name("postgresql.log"))
    with private_db as (db_port, password):
        return run_application(cfg, jmeter, psql, java, log, HOST, db_port, DATABASE, ROLE, SCHEMA,
                               password, create_schema=True)


def run_application(cfg, jmeter, psql, java, log, db_host, db_port, database, db_user, schema,
                    password, create_schema):
    if not password:
        raise RuntimeError("A PostgreSQL password is required")
    project = ROOT.parent
    jar = project / "build/libs/city-lab2.jar"
    app_env = dict(os.environ, TEST_DB_PASSWORD=password)
    runner_env = dict(os.environ, PGPASSWORD=password, PGCLIENTENCODING="UTF8",
                      HEAP="-Xms32m -Xmx192m -XX:MaxMetaspaceSize=112m",
                      GC_ALGO="-XX:+UseSerialGC")
    if Path(java) == Path("/usr/local/openjdk17/bin/java"):
        runner_env["JAVA_HOME"] = "/usr/local/openjdk17"

    print(f"Test target: {db_host}:{db_port}/{database} schema {schema}; HTTP {HOST}:{cfg.port}", flush=True)
    print(f"Application log: {log}", flush=True)
    with log.open("wb") as stream:
        app = subprocess.Popen([
            java, "-Xms64m", "-Xmx256m", "-XX:+UseSerialGC", "-XX:MaxMetaspaceSize=128m",
            "-XX:CompressedClassSpaceSize=48m", "-XX:ReservedCodeCacheSize=64m",
            "-Duser.timezone=UTC", "-jar", str(jar), "--spring.profiles.active=jmeter",
            f"--server.address={HOST}", f"--server.port={cfg.port}",
            f"--spring.datasource.url=jdbc:postgresql://{db_host}:{db_port}/{database}",
            f"--spring.datasource.username={db_user}", "--spring.datasource.password=${TEST_DB_PASSWORD}",
            f"--spring.datasource.hikari.schema={schema}", f"--spring.flyway.schemas={schema}",
            f"--spring.flyway.default-schema={schema}", f"--spring.flyway.create-schemas={str(create_schema).lower()}",
            f"--spring.flyway.enabled={str(not getattr(cfg, 'reuse_school_schema', False)).lower()}",
        ], cwd=project, env=app_env, stdout=stream, stderr=subprocess.STDOUT)
        try:
            wait_for_application(app, SimpleNamespace(host=HOST, port=cfg.port),
                                 dict(database=database, schema=schema, port=db_port), log)
            return subprocess.call([
                sys.executable, str(ROOT / "run.py"), "--jmeter", jmeter, "--psql", psql,
                "--host", HOST, "--port", str(cfg.port), "--db-host", db_host,
                "--db-name", database, "--db-port", str(db_port), "--db-user", db_user,
                "--schema", schema, "--scenario", cfg.scenario,
                "--repetitions", str(cfg.repetitions),
            ], cwd=project, env=runner_env)
        finally:
            if app.poll() is None:
                app.terminate()
                try:
                    app.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    app.kill()
                    app.wait()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        raise SystemExit(f"Helios JMeter stopped: {error}")
    except KeyboardInterrupt:
        raise SystemExit(130)
