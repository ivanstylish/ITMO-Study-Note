import argparse
import collections
import csv
import http.cookiejar
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import urllib.parse
import urllib.request


ROOT = Path(__file__).resolve().parent


def school_schema_binding(role, schema):
    return ROOT / "runs" / f".school-{role}-{schema}.test-schema"


class Session:
    def __init__(self, config):
        self.url = f"http://{config.host}:{config.port}"
        self.client = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
        )
        self.csrf = None

    def request(self, path, body=None, form=False):
        headers = {}
        data = None
        if body is not None:
            if form:
                data = urllib.parse.urlencode(body).encode()
                headers["Content-Type"] = "application/x-www-form-urlencoded"
            else:
                data = json.dumps(body).encode()
                headers["Content-Type"] = "application/json"
            headers[self.csrf["header"]] = self.csrf["token"]
        with self.client.open(urllib.request.Request(self.url + path, data=data, headers=headers), timeout=20) as resp:
            return json.load(resp)

    def register(self, username, password):
        self.csrf = self.request("/auth/csrf")
        self.request("/auth/register", dict(username=username, password=password, confirmation=password))

    def login(self, username, password):
        self.csrf = self.request("/auth/csrf")
        self.request("/login", dict(username=username, password=password), form=True)
        self.csrf = self.request("/api/session")


def sql(config, query):
    return subprocess.check_output([
        config.psql, "-X", "-qAt", "-w", "-v", "ON_ERROR_STOP=1", "-h", config.db_host,
        "-p", str(config.db_port), "-U", config.db_user, "-d", config.db_name, "-c", query,
    ], text=True, encoding="utf-8", timeout=30).strip()


PLANS = ("01-crud", "02-conflicts", "03-uniqueness", "04-import")
CITY_INPUT = dict(area=10, population="50", capital=False, standardOfLiving="LOW")


def prepare(config, plan, run_id, folder):
    settings = dict(host=config.host, port=config.port, run=run_id)
    accounts = [(f"{run_id}_{role}", secrets.token_urlsafe(18))
                for role in ("user1", "user2", "admin1", "admin2")]
    for user, password in accounts:
        Session(config).register(user, password)
    settings["userOne"], settings["userTwo"] = accounts[0][0], accounts[1][0]
    quoted = ",".join(f"'{user}'" for user, _ in accounts)
    schema = config.schema
    if sql(config, f"select count(*) from {schema}.app_user where username in ({quoted})") != "4":
        raise RuntimeError("The HTTP application and psql connect to different test databases or schemas")
    admins = ",".join(f"'{user}'" for user, _ in accounts[2:])
    sql(config, f"update {schema}.app_user set is_admin=true where username in ({admins})")

    for key, selected in (("users", accounts[:2]), ("admins", accounts[2:])):
        file = folder / f"{key}.csv"
        with file.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["slot", "username", "password"])
            writer.writerows((slot, *row) for slot, row in enumerate(selected, 1))
        settings[key] = file.as_posix()

    app = Session(config)
    app.login(*accounts[0])
    origin = 10**12 + 100 * secrets.randbelow(10**9)

    def point(offset, y=2):
        return dict(x=str(origin + offset), y=y)

    def record(name, offset):
        return dict(CITY_INPUT, name=f"{run_id}-{name}", coordinates=point(offset),
                    governor=dict(name=f"{run_id}-governor", age=40, height=175))

    def batch(key, *rows):
        file = folder / f"{key}.json"
        file.write_text(json.dumps(rows), encoding="utf-8")
        settings[key] = file.as_posix()

    if plan != "04-import":
        settings["point"] = app.request("/api/coordinates", point(0))["id"]
    fixtures = {
        "01-crud": ("edit1", "edit2", "delete1", "delete2"),
        "02-conflicts": ("sharedUpdate", "sharedDelete", "mixed"),
    }
    for fixture in fixtures.get(plan, ()):
        item = app.request("/api/cities", dict(CITY_INPUT, name=f"{run_id}-{fixture}",
                                              coordinatesId=settings["point"]))
        settings[fixture + "Id"], settings[fixture + "Version"] = item["id"], item["version"]

    if plan == "01-crud":
        for slot in (1, 2):
            batch(f"separate{slot}", record(f"import-{slot}", slot))
    elif plan == "03-uniqueness":
        batch("mixedFile", record("unique-mixed", 1))
        batch("sameName1", record("unique-import", 2))
        batch("sameName2", record("unique-import", 3))
        settings["samePair"] = json.dumps(point(10))
        settings["distinctPair1"] = json.dumps(point(20))
        settings["distinctPair2"] = json.dumps(point(20, 3))
        edit = app.request("/api/coordinates", point(30))
        app.request("/api/coordinates", point(31))
        settings["editPoint"] = edit["id"]
        settings["editPair"] = json.dumps(dict(point(31), version=edit["version"]))
        settings["mixedPair"] = json.dumps(point(40))
        batch("mixedPairFile", record("coord-mixed", 40))
        batch("samePairFile1", record("coord-import-1", 50))
        batch("samePairFile2", record("coord-import-2", 50))
    elif plan == "04-import":
        for slot in (1, 2):
            batch(f"validFile{slot}", record(f"valid-{slot}", slot))
        batch("invalidFile", record("field-first", 3), dict(record("field-last", 4), area=0))
        batch("invalidNestedFile", record("nested-first", 5),
              dict(record("nested-last", 6), coordinates=point(6, -531)))
        batch("duplicateNameFile", record("same-name", 7), record("same-name", 8))
        batch("duplicatePairFile", record("pair-first", 9), record("pair-last", 9))
    return settings, origin, quoted


def verify(config, plan, run_id, origin, accounts, samples):
    codes = collections.defaultdict(list)
    errors = []
    for sample in samples:
        label, code = sample["label"], sample["responseCode"]
        codes[label].append(code)
        if sample["success"] != "true" or not code.isdecimal() or int(code) >= 500:
            errors.append(f"{label}: {code} {sample.get('failureMessage', '')}".strip())

    def expect(labels, *outcomes):
        actual = sorted(code for label in labels.split() for code in codes[label])
        if actual not in [sorted(outcome.split()) for outcome in outcomes]:
            errors.append(f"{labels}: expected {outcomes}, got {actual}")

    def check(value, expected, label):
        if value != expected:
            errors.append(f"{label}: expected {expected}, got {value}")

    auth_steps = ("Fetch anonymous CSRF", "Sign in", "Fetch session CSRF")
    threads = {"01-crud": 8, "02-conflicts": 6, "03-uniqueness": 15, "04-import": 10}
    for step in auth_steps:
        check(codes[step], ["200"] * threads[plan], step)

    schema = config.schema
    names = collections.Counter(sql(config, f"select name from {schema}.city "
                                    f"where left(name, {len(run_id)}) = '{run_id}'").splitlines())
    coordinate_rows = collections.Counter(sql(config, f"select (x-{origin})||':'||y from {schema}.coordinates "
                                              f"where x between {origin} and {origin+99}").splitlines())
    history = sql(config, f"select status||':'||coalesce(created_count::text,'-') from {schema}.import_history "
                          f"where username in ({accounts})").splitlines()
    governors = int(sql(config, f"select count(*) from {schema}.human where name='{run_id}-governor'"))

    def cities(suffixes, expected):
        for suffix in suffixes.split():
            check(names[f"{run_id}-{suffix}"], expected, f"city {suffix}")

    def points(keys, expected):
        for key in keys.split():
            check(coordinate_rows[key], expected, f"coordinate {key}")

    def imports(total, successful):
        check(sorted(history), sorted(["SUCCEEDED:1"] * successful + ["FAILED:-"] * (total - successful)),
              "import history")
        check(governors, successful, "persisted nested governors")

    if plan == "01-crud":
        for label in ("01.create", "02.edit", "03.delete"):
            expect(label, "200 200")
        expect("04.import", "201 201")
        cities("create-1 create-2 edited-1 edited-2 import-1 import-2", 1)
        cities("edit1 edit2 delete1 delete2", 0)
        points("1:2 2:2", 1)
        imports(2, 2)
    elif plan == "02-conflicts":
        expect("05.sameUpdate", "200 409")
        expect("06.sameDelete", "200 404", "200 409")
        expect("07.update 07.delete", "200 404", "200 409")
        cities("sharedUpdate sharedDelete mixed", 0)
        check(sum(names[f"{run_id}-winner-{slot}"] for slot in (1, 2)), 1, "shared update winner")
        cities("mixed-updated", int(codes["07.update"] == ["200"]))
    elif plan == "03-uniqueness":
        expect("08.uniqueCreate", "200 409")
        expect("09.create 09.import", "200 409", "201 409")
        expect("10.uniqueImport", "201 409")
        expect("13.coordinateSame", "200 409")
        expect("14.coordinateDistinct", "200 200")
        expect("15.coordinateEdit", "409")
        expect("16.coordinateCreate 16.coordinateImport", "200 409", "201 409")
        expect("17.coordinateImport", "201 409")
        cities("unique-create unique-mixed unique-import", 1)
        cities("coord-mixed", int("201" in codes["16.coordinateImport"]))
        check(sum(names[f"{run_id}-coord-import-{slot}"] for slot in (1, 2)), 1, "nested coordinate winner")
        points("10:2 20:2 20:3 30:2 31:2 40:2 50:2", 1)
        check(coordinate_rows["2:2"] + coordinate_rows["3:2"], 1, "nested coordinates of the shared city name")
        check(coordinate_rows["1:2"], int("201" in codes["09.import"]), "nested coordinates of mixed city race")
        successful = sum(codes[label].count("201") for label in
                         ("09.import", "10.uniqueImport", "16.coordinateImport", "17.coordinateImport"))
        imports(6, successful)
    else:
        expect("18.validImport", "201 201")
        for label, code in (("11.rollback", "400"), ("19.rollback", "400"),
                            ("20.rollback", "409"), ("21.rollback", "409")):
            expect(label, code)
        expect("12.userHistory", "200 200")
        expect("12.adminHistory", "200 200")
        cities("valid-1 valid-2", 1)
        cities("field-first field-last nested-first nested-last same-name pair-first pair-last", 0)
        points("1:2 2:2", 1)
        points("3:2 4:2 5:2 6:-531 7:2 8:2 9:2", 0)
        imports(6, 2)

    times = [(int(s["timeStamp"]), int(s["elapsed"])) for s in samples]
    elapsed = (max(start + duration for start, duration in times) - min(start for start, _ in times)) if times else 0
    return dict(plan=plan, run=run_id, samples=len(samples), response_codes=dict(codes),
                city_counts=dict(names), coordinate_counts=dict(coordinate_rows),
                governors=governors, history=history, errors=errors,
                http_4xx_5xx=sum(400 <= int(s["responseCode"]) < 600 for s in samples if s["responseCode"].isdecimal()),
                mean_ms=round(sum(duration for _, duration in times) / len(times), 2) if times else None,
                requests_per_second=round(1000 * len(times) / elapsed, 2) if elapsed else None)


def jmeter_command(executable):
    if os.name == "nt" and Path(executable).suffix.lower() == ".bat":
        return ["java", "-jar", str(Path(executable).resolve().with_name("ApacheJMeter.jar"))]
    return [executable]


def run_plan(config, plan, parent):
    folder = parent / plan
    folder.mkdir()
    suffix = plan.split("-")[0]
    try:
        run_id = parent.name + suffix
        settings, origin, accounts = prepare(config, plan, run_id, folder)
        properties = folder / "test.properties"
        properties.write_text("".join(f"{key}={value}\n" for key, value in settings.items()), encoding="utf-8")
        test = ROOT / "scenarios" / (plan + ".jmx")
        if config.prepare_only:
            print(f'GUI: run JMeter from "{test.parent}" with -q "{properties}" -t "{test}"', flush=True)
            return None

        jtl = folder / "results.jtl"
        command = jmeter_command(config.jmeter) + [
            "-n", "-t", str(test), "-q", str(properties), "-l", str(jtl), "-j", str(folder / "jmeter.log"),
            "-Jjmeter.save.saveservice.output_format=csv", "-Jjmeter.save.saveservice.print_field_names=true",
        ]
        if not config.no_dashboard:
            command.extend(("-e", "-o", str(folder / "html-report")))
        subprocess.run(command, cwd=test.parent, check=True, timeout=180)
        with jtl.open(newline="", encoding="utf-8-sig") as stream:
            summary = verify(config, plan, run_id, origin, accounts, list(csv.DictReader(stream)))
        if not config.no_dashboard and not (folder / "html-report" / "index.html").is_file():
            summary["errors"].append("JMeter dashboard was not generated")
        summary["database_default_isolation"] = sql(config, "show transaction_isolation")
        (folder / "database-and-http.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(f"{folder}: {summary['samples']} requests, {len(summary['errors'])} verification errors", flush=True)
        return summary
    finally:
        if not config.prepare_only:
            for name in ("users.csv", "admins.csv", "test.properties"):
                (folder / name).unlink(missing_ok=True)


def run(config):
    expected_target = dict(database=config.db_name, schema=config.schema, port=config.db_port)
    if Session(config).request("/auth/test-target") != expected_target:
        raise RuntimeError(f"JMeter requires the test application connected to {expected_target}.")
    plans = PLANS if config.scenario == "all" else (config.scenario,)
    parent = ROOT / "runs" / ("l2_" + secrets.token_hex(5))
    parent.mkdir(parents=True)
    results = [run_plan(config, plan, parent) for plan in plans]
    if config.prepare_only:
        return True
    lines = ["# JMeter business verification", "",
             "| Plan | Samples | HTTP 4xx/5xx | Business errors | Mean ms | Requests/s |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for result in results:
        lines.append("| {plan} | {samples} | {http_4xx_5xx} | {errors} | {mean_ms} | {requests_per_second} |"
                     .format_map(dict(result, errors=len(result["errors"]))))
    lines.extend(["", "See each plan's database-and-http.json for HTTP codes and final database state."])
    (parent / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return all(not result["errors"] for result in results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Exercise Lab 2 with independent JMeter plans and PostgreSQL checks.")
    parser.add_argument("--jmeter", required=True, help="Path to jmeter or jmeter.bat")
    parser.add_argument("--psql", default="psql")
    parser.add_argument("--host", default="127.0.0.1", choices=("127.0.0.1", "localhost"))
    parser.add_argument("--port", type=int, default=18092)
    parser.add_argument("--db-port", type=int, default=5432)
    parser.add_argument("--db-host", default="127.0.0.1")
    parser.add_argument("--db-name", choices=("city_lab2_test", "studs"), default="city_lab2_test")
    parser.add_argument("--db-user", default="lab_test")
    parser.add_argument("--schema", default="lab1_info")
    parser.add_argument("--scenario", choices=("all", *PLANS), default="all")
    parser.add_argument("--repetitions", type=int, default=3, choices=range(1, 11))
    parser.add_argument("--prepare-only", action="store_true", help="Create fixtures and properties for one GUI plan")
    parser.add_argument("--no-dashboard", action="store_true", help="Skip HTML generation for timed comparisons")
    cfg = parser.parse_args()
    if cfg.db_name == "studs":
        if (cfg.db_host != "pg" or cfg.db_port != 5432
                or not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", cfg.db_user)
                or not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", cfg.schema)
                or not school_schema_binding(cfg.db_user, cfg.schema).is_file()):
            parser.error("Use run-helios.py --school-schema with a dedicated, pre-existing school schema")
    elif cfg.db_host != "127.0.0.1" or not re.fullmatch(r"lab1_info|lab2_[a-z0-9_]{1,58}", cfg.schema):
        parser.error("Use a dedicated lowercase schema in city_lab2_test on loopback")
    if cfg.prepare_only and cfg.scenario == "all":
        parser.error("--prepare-only requires one plan")
    try:
        outcomes = [run(cfg) for _ in range(1 if cfg.prepare_only else cfg.repetitions)]
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Test run stopped: {error}\n")
    raise SystemExit(0 if all(outcomes) else 1)
