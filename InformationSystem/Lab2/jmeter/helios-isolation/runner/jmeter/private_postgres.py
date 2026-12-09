import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager


DATABASE = "city_lab2_test"
ROLE = "lab2_jmeter"
SCHEMA = "lab2_jmeter_private"
HOST = "127.0.0.1"


def postgres_tools(bin_dir=None):
    suffix = ".exe" if os.name == "nt" else ""
    names = ("initdb", "postgres", "pg_ctl", "createdb")
    if bin_dir:
        tools = {name: shutil.which(str(Path(bin_dir).resolve() / (name + suffix))) for name in names}
    else:
        first = shutil.which("initdb")
        if first:
            tools = postgres_tools(Path(first).resolve().parent)
            if tools:
                return tools
        candidates = [Path("/usr/local/bin"), *Path("/usr/local").glob("pgsql*/bin"),
                      *Path("/usr/local/lib").glob("postgresql*/bin")]
        if os.name == "nt":
            candidates = sorted(Path("C:/Program Files/PostgreSQL").glob("*/bin"), reverse=True)
        for candidate in candidates:
            tools = postgres_tools(candidate)
            if tools:
                return tools
        return None
    return tools if all(tools.values()) else None


@contextmanager
def temporary_database(tools, log):
    password = secrets.token_hex(18)
    with tempfile.TemporaryDirectory(prefix="lab2-jmeter-pg-", dir=log.parent) as directory:
        root = Path(directory)
        data = root / "data"
        password_file = root / "password"
        password_file.write_text(password + "\n", encoding="ascii")
        with log.open("ab") as stream:
            def execute(arguments, **options):
                subprocess.run(arguments, stdout=stream, stderr=subprocess.STDOUT,
                               check=True, **options)

            print(f"Initializing private PostgreSQL. Log: {log}", flush=True)
            try:
                execute([tools["initdb"], "-D", str(data), "-U", ROLE, "-A", "scram-sha-256",
                         f"--pwfile={password_file}", "--locale=C", "--encoding=UTF8"], timeout=90)
            finally:
                password_file.unlink(missing_ok=True)

            with socket.socket() as listener:
                listener.bind((HOST, 0))
                port = listener.getsockname()[1]
            started = False
            try:
                server_log = log.with_name(log.stem + "-server.log")
                execute([tools["pg_ctl"], "-D", str(data), "-l", str(server_log), "-w", "-t", "20",
                         "-o", f"-h {HOST} -p {port} -c unix_socket_directories= -c shared_buffers=16MB",
                         "start"], timeout=25)
                started = True
                execute([tools["createdb"], "-w", "-h", HOST, "-p", str(port), "-U", ROLE, DATABASE],
                        timeout=20, env=dict(os.environ, PGPASSWORD=password))
                yield port, password
            finally:
                if started or (data / "postmaster.pid").exists():
                    execute([tools["pg_ctl"], "-D", str(data), "-m", "fast", "-w", "-t", "20", "stop"],
                            timeout=25)
