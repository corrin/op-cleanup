"""Private local regression ledger for evidence-derived control tests."""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import unittest
from datetime import date, datetime, timedelta
from contextlib import closing
from time import monotonic

import win32crypt
from playwright.sync_api import sync_playwright

import rotation_recording as evidence
from rotation_corpus import Coverage, describe_coverage, rebuild
from offline_controls import Model, OfflineBrowser, disposable, exercise

ROOT = Path(os.environ["LOCALAPPDATA"]) / "RotationAssistant"
LAB = ROOT / "offline"
TARGET = 10
sqlite3.register_adapter(date, date.isoformat)


def seal(value):
    return win32crypt.CryptProtectData(value.encode(), None, None, None, None, 1)


def read(blob):
    return win32crypt.CryptUnprotectData(blob, None, None, None, 1)[1].decode()


def open_db(folder):
    folder.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(folder / "controls.sqlite3", timeout=1)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS recordings(id TEXT PRIMARY KEY, site TEXT, events TEXT, hash TEXT);
    CREATE TABLE IF NOT EXISTS packages(id TEXT PRIMARY KEY, body TEXT, hash TEXT);
    CREATE TABLE IF NOT EXISTS sequences(id TEXT PRIMARY KEY, body TEXT);
    CREATE TABLE IF NOT EXISTS sources(path TEXT PRIMARY KEY, recording TEXT);
    CREATE TABLE IF NOT EXISTS accounts(id INTEGER PRIMARY KEY, recording TEXT, current BLOB,
        pending BLOB, server BLOB, last_verified TEXT);
    CREATE TABLE IF NOT EXISTS attempts(day TEXT, account INTEGER, recording TEXT,
        start TEXT, ms INTEGER, result TEXT, reason TEXT, PRIMARY KEY(day, account));
    CREATE TABLE IF NOT EXISTS gaps(recording TEXT, reason TEXT, first_seen TEXT,
        PRIMARY KEY(recording,reason));
    CREATE TABLE IF NOT EXISTS steps(day TEXT, account INTEGER, ordinal INTEGER,
        source TEXT, destination TEXT, event_index INTEGER, PRIMARY KEY(day,account,ordinal));
    CREATE TABLE IF NOT EXISTS form_checks(day TEXT, name TEXT, result TEXT,
        PRIMARY KEY(day,name));
    """)
    return db


def compare(db, trace, data):
    index = Coverage()
    if data["format"] == "sequence/1":
        for _, other in sequences(db):
            index.add(other["site"], evidence.sequence(other))
    elif db.execute("SELECT 1 FROM packages LIMIT 1").fetchone():
        sites = dict(db.execute("SELECT id, site FROM recordings"))
        for key, item in load(db).items():
            index.add(sites[key], item)
    describe_coverage(index, data["site"], trace)


def ingest(db, path):
    trace, data = evidence.read(path)
    body = json.dumps(data, sort_keys=True)
    if data["format"] == "sequence/1":
        with db:
            source = str(path.resolve())
            saved = db.execute("SELECT recording FROM sources WHERE path=?", (source,)).fetchone()
            if saved and saved[0] != trace.run:
                raise evidence.Unrecorded("changed recording requires a new source path")
            db.execute("INSERT OR IGNORE INTO sequences VALUES(?,?)", (trace.run, body))
            db.execute("INSERT OR IGNORE INTO sources VALUES(?,?)", (source, trace.run))
        return trace
    events = json.dumps(data["events"])
    with db:
        row = db.execute("SELECT site,events,hash FROM recordings WHERE id=?", (trace.run,)).fetchone()
        expected = data["site"], events, evidence.digest(events.encode())
        if row and row != expected:
            raise evidence.Unrecorded("conflicting event history")
        stored = db.execute("SELECT body,hash FROM packages WHERE id=?", (trace.run,)).fetchone()
        package = body, evidence.digest(body.encode())
        if stored and stored != package:
            raise evidence.Unrecorded("conflicting recording")
        if not row:
            db.execute("INSERT INTO recordings VALUES(?,?,?,?)", (trace.run, *expected))
            for _ in range(15):
                initial = seal(disposable())
                db.execute("INSERT INTO accounts(recording,current,server) VALUES(?,?,?)",
                           (trace.run, initial, initial))
        if not stored:
            db.execute("INSERT INTO packages VALUES(?,?,?)", (trace.run, *package))
    return trace


def sequences(db):
    for key, body in db.execute("SELECT id,body FROM sequences"):
        if evidence.digest(body.encode())[:16] != key:
            raise evidence.Unrecorded("sequence checksum")
        yield key, json.loads(body)


def check_sequences(db, browser, day):
    passed = True
    for key, data in sequences(db):
        trace = evidence.sequence(data)
        model = Model(trace, "case@example.invalid", disposable())
        ui = OfflineBrowser(browser, model)
        try:
            exercise(ui, model.account, model.password, disposable(), None, sequence_only=True)
            if len(model.visited) != len(trace.steps):
                raise evidence.Unrecorded("incomplete sequence")
            result = "SEQUENCE_PASS"
        except evidence.Unrecorded:
            result = "UNRECORDED"
            passed = False
        finally:
            ui.close()
        if ui.requests:
            raise RuntimeError("Offline isolation failure")
        name = data["site"] + " " + key
        with db:
            db.execute("INSERT OR REPLACE INTO form_checks VALUES(?,?,?)", (day, name, result))
    return passed


def load(db):
    traces = {}
    for run, site, events, checksum, body, digest in db.execute(
            "SELECT * FROM recordings LEFT JOIN packages USING(id)"):
        if not body or evidence.digest(body.encode()) != digest or evidence.digest(events.encode()) != checksum:
            raise evidence.Unrecorded("missing package or checksum mismatch")
        data = json.loads(body)
        if (data["run"], data["site"], data["events"]) != (run, site, json.loads(events)):
            raise evidence.Unrecorded("inconsistent inventory")
        traces[run] = evidence.project(data)
    if not traces and not db.execute("SELECT 1 FROM sequences LIMIT 1").fetchone():
        raise evidence.Unrecorded("empty inventory")
    return traces


def daily(db, day):
    return db.execute("SELECT COUNT(*) FROM attempts WHERE day=? AND result='CONTROL_PASS'", (day,)).fetchone()[0]


def check_forms(db, day):
    from test_recorded_forms import RecordedForms
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(RecordedForms)
    results = []
    for case in suite:
        check = case.run()
        status = ("UNRECORDED" if check.skipped else
                  "FORM_PASS" if check.wasSuccessful() else "ERROR")
        results.append((day, case.id().split(".")[-1], status))
    with db:
        db.executemany("INSERT OR REPLACE INTO form_checks VALUES(?,?,?)", results)
    return bool(results) and all(row[2] == "FORM_PASS" for row in results)


def report(db, today):
    first = db.execute("SELECT min(day) FROM attempts").fetchone()[0]
    print("Offline control checks only. No verified live rotations.")
    for name, status in db.execute("SELECT name,result FROM form_checks WHERE day=? ORDER BY name", (today,)):
        print(name, status)
    for site, total in db.execute("SELECT site,count(*) FROM recordings GROUP BY site"):
        print(site, total, "CONTROL_ONLY")
    if first:
        day = date.fromisoformat(first)
        while day <= today:
            count = daily(db, day)
            print(day, "passed", count, "shortfall", max(0, TARGET-count))
            day += timedelta(days=1)
    for recording, reason, first_seen in db.execute("SELECT * FROM gaps"):
        print("UNRECORDED", recording, reason, first_seen)
    for result, reason, count in db.execute("SELECT result,reason,count(*) FROM attempts GROUP BY result,reason"):
        print(result, reason, count)


def run_one(db, browser, screens, day, account, mismatch=False):
    started = monotonic()
    now = datetime.now().astimezone().isoformat()
    candidate = disposable()
    with db:
        db.execute("INSERT INTO attempts VALUES(?,?,?,?,0,'RUNNING','')",
                   (day, account, screens.run, now))
        db.execute("UPDATE accounts SET pending=? WHERE id=?", (seal(candidate),account))
    old, server = db.execute("SELECT current,server FROM accounts WHERE id=?", (account,)).fetchone()
    identity = f"case-{account}@example.invalid"
    model = Model(screens, identity, read(server))
    ui = OfflineBrowser(browser, model)

    def save():
        with db:
            db.execute("UPDATE accounts SET server=? WHERE id=?", (seal(model.password), account))
        stored, = db.execute("SELECT pending FROM accounts WHERE id=?", (account,)).fetchone()
        if read(stored) != model.password:
            raise RuntimeError("Storage mismatch")
        return read(stored)

    try:
        try:
            exercise(ui, identity, read(old), candidate, save, mismatch)
        finally:
            ui.close()
        if ui.requests:
            raise RuntimeError("Isolation failure")
        if date.today() != day:
            raise RuntimeError("Local day changed")
        result, reason = "CONTROL_PASS", ""
    except evidence.Unrecorded as error:
        result, reason = "UNRECORDED", str(error)
    except Exception as error:
        result, reason = "ERROR", model.state + " " + type(error).__name__
    with db:
        db.executemany("INSERT INTO steps VALUES(?,?,?,?,?,?)",
                       [(day,account,i,*step) for i,step in enumerate(model.visited)])
        if result == "CONTROL_PASS":
            db.execute("UPDATE accounts SET current=server,pending=NULL,last_verified=? WHERE id=?", (day,account))
        elif model.old is None:
            db.execute("UPDATE accounts SET pending=NULL WHERE id=?", (account,))
        if result == "UNRECORDED":
            db.execute("INSERT OR IGNORE INTO gaps VALUES(?,?,?)", (screens.run,reason,now))
        db.execute("UPDATE attempts SET result=?,reason=?,ms=? WHERE day=? AND account=?",
                   (result,reason,round((monotonic()-started)*1000),day,account))
    print(day, account, result, reason, flush=True)
    if ui.requests:
        raise RuntimeError("Offline isolation failure")
    return result


def batch(db, browser, screens, day, stop_at=TARGET):
    with db:
        db.execute("""UPDATE accounts SET pending=NULL WHERE current=server AND id IN
                      (SELECT account FROM attempts WHERE result='RUNNING')""")
        db.execute("UPDATE attempts SET result='INTERRUPTED' WHERE result='RUNNING'")
    queue = db.execute("""SELECT id,recording FROM accounts WHERE pending IS NULL
        AND id NOT IN (SELECT account FROM attempts WHERE day=?)
        ORDER BY row_number() OVER (PARTITION BY recording ORDER BY last_verified,id),last_verified,id""",
        (day,)).fetchall()
    if any(run not in screens for _,run in queue):
        raise evidence.Unrecorded("missing recording")
    for account, run in queue:
        if daily(db,day) >= stop_at or date.today() != day:
            break
        run_one(db,browser,screens[run],day,account)
    return daily(db,day)


def launch(pw):
    return pw.chromium.launch(args=["--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND"])


def main():
    import msvcrt
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["run","report","audit","import","inspect","rebuild","benchmark"])
    parser.add_argument("file", nargs="?", type=Path)
    args = parser.parse_args()
    if (args.command in {"inspect", "import"}) != bool(args.file):
        parser.error("inspect and import require one JSON file. Other commands take no file.")
    LAB.mkdir(exist_ok=True, parents=True)
    with (LAB / "batch.lock").open("a+b") as lock, closing(open_db(LAB)) as db:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        day = date.today()
        if args.command == "report":
            report(db,day)
            return
        forms_ok = check_forms(db, day) if args.command == "run" else True
        try:
            if args.file:
                if args.command == "inspect":
                    trace, data = evidence.read(args.file)
                    if data["format"] == "sequence/1":
                        print("Action sequence only. Matching form values and recorded sign-in and sign-out navigation.")
                    compare(db, trace, data)
                    return
                trace = ingest(db, args.file)
                print(trace.run, "imported", len(trace.steps), "observed transitions")
                return
            if args.command in {"rebuild", "benchmark"}:
                index = rebuild(db, 2000 if args.command == "benchmark" else 0)
                for _, data in sequences(db):
                    describe_coverage(index, data["site"], evidence.sequence(data))
                return
            screens = load(db)
            if db.execute("SELECT 1 FROM sequences LIMIT 1").fetchone():
                if db.execute("SELECT id FROM sequences EXCEPT SELECT recording FROM sources").fetchone():
                    raise evidence.Unrecorded("missing raw source registration")
                rebuild(db)
            if args.command == "audit":
                for _, data in sequences(db):
                    evidence.sequence(data)
        except evidence.Unrecorded as error:
            if args.command == "inspect":
                raise SystemExit("UNRECORDED " + str(error))
            with db:
                db.execute("INSERT OR IGNORE INTO gaps VALUES(?,?,?)", ("import" if args.file else "inventory",str(error),day))
            raise SystemExit("UNRECORDED " + str(error))
        print(len(screens), "control recordings,", db.execute("SELECT count(*) FROM sequences").fetchone()[0], "sequences")
        if args.command == "run":
            with sync_playwright() as pw:
                browser = launch(pw)
                try:
                    forms_ok = check_sequences(db, browser, day) and forms_ok
                    if screens and daily(db,day) < TARGET:
                        batch(db,browser,screens,day)
                finally:
                    browser.close()
        report(db,day)
        if args.command == "run" and (not forms_ok or daily(db,day) < TARGET):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
