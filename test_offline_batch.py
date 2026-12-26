"""Offline regression checks against private recordings."""
from contextlib import closing
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from rotation_corpus import Coverage, rebuild
from unittest import TestCase, skipUnless
import os
import json
import rotation_recording as evidence


class ImportTests(TestCase):
    def test_reddit_chrome_sequence(self):
        self.check_sequence("reddit.com", [11, 12, 13, 14, 27, 28, 29, 38, 39, 40])

    def test_github_chrome_sequence(self):
        self.check_sequence("github.com", [11, 12, 13, 14, 15, 16, 29, 30, 31, 32, 33, 42, 43, 44, 45])

    def test_adobe_chrome_sequence(self):
        self.check_sequence("adobe.com", [5, 7, 8, 9, 10, 12, 15, 16, 17, 19, 21, 22, 23])

    def check_sequence(self, site, indices):
        root = Path(os.environ.get("LOCALAPPDATA", ".")) / "RotationAssistant" / "captures"
        path = root / site / "001" / "flow.json"
        if not path.exists():
            self.skipTest("Private Chrome export unavailable")
        trace, data = evidence.read(path)
        self.assertEqual(data["format"], "sequence/1")
        self.assertEqual(list(trace.evidence.values()), indices)
        steps = json.loads(path.read_text(encoding="utf-8-sig"))["steps"]
        for step in steps:
            if step["type"] == "change":
                self.assertFalse(step["value"] in json.dumps(data))
        with self.assertRaises(evidence.Unrecorded):
            evidence.compile_chrome(steps[:-1])
        for index, _, role in data["events"]:
            if role not in {"login-submit", "nav-sign-out"} and index != indices[-1]:
                continue
            altered = list(steps)
            altered[index-1] = dict(steps[index-1], assertedEvents=[])
            with self.assertRaisesRegex(evidence.Unrecorded, "navigation"):
                evidence.compile_chrome(altered)
        altered = list(steps)
        changes = [i for i, step in enumerate(steps) if step["type"] == "change"]
        altered[changes[-1]] = dict(steps[changes[-1]], value=steps[changes[1]]["value"])
        with self.assertRaisesRegex(evidence.Unrecorded, "inconsistent"):
            evidence.compile_chrome(altered)
        if os.name == "nt":
            with TemporaryDirectory() as folder, closing(lab.open_db(Path(folder))) as db:
                lab.ingest(db, path)
                lab.ingest(db, path)
                self.assertEqual(list(lab.sequences(db)), [(trace.run, data)])
                self.assertEqual(db.execute("SELECT count(*) FROM accounts").fetchone()[0], 0)
                with sync_playwright() as pw:
                    browser = lab.launch(pw)
                    self.assertTrue(lab.check_sequences(db, browser, date.today()))
                    browser.close()
                self.assertEqual(lab.daily(db, date.today()), 0)

    def test_operation_coverage(self):
        root = Path(os.environ.get("LOCALAPPDATA", ".")) / "RotationAssistant" / "captures"
        paths = [root / site / "001" / "flow.json" for site in ("reddit.com", "github.com")]
        if not all(path.exists() for path in paths):
            self.skipTest("Private exports unavailable")
        first, second = [evidence.read(path)[0] for path in paths]
        index = Coverage()
        index.add("reddit.com", first)
        index.add("github.com", second)
        shared, total, unseen, exact = index.measure("github.com", second)
        self.assertEqual((shared, total, exact), (11, 15, 0))
        self.assertEqual({action for action, fields in unseen}, {"nav-settings", "nav-login", "nav-confirm"})
        self.assertEqual(index.measure("reddit.com", first)[:2], (10, 10))
        if os.name == "nt":
            with TemporaryDirectory() as folder, closing(lab.open_db(Path(folder))) as db:
                for path in paths:
                    lab.ingest(db, path)
                self.assertEqual(index.sites, rebuild(db).sites)
                db.execute("UPDATE sources SET recording='invalid'")
                with self.assertRaisesRegex(evidence.Unrecorded, "source regression"):
                    rebuild(db)

    def test_video_is_not_an_action_log(self):
        for suffix in (".mp4", ".webm"):
            with self.assertRaisesRegex(evidence.Unrecorded, "JSON"):
                evidence.read(Path("input" + suffix))

    def test_partial_chrome_export(self):
        root = Path(os.environ.get("LOCALAPPDATA", ".")) / "RotationAssistant" / "captures"
        path = root / "toolshop-20261225-100444" / "flow.json"
        if not path.exists():
            self.skipTest("Private Chrome export unavailable")
        with self.assertRaisesRegex(evidence.Unrecorded, "change-password-submit@71"):
            evidence.read(path)


if os.name == "nt":
    import offline_batch as lab
    from playwright.sync_api import sync_playwright


@skipUnless(os.name == "nt", "Windows DPAPI")
class EvidenceTests(TestCase):
    def setUp(self):
        self.source = lab.LAB / "recordings" / "da5715b7f4c0.json"
        if not self.source.is_file():
            self.skipTest("Private Toolshop evidence unavailable")
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)

    def test_coverage(self):
        trace, data = lab.evidence.read(self.source)
        for index in set(step[-1] for step in data["steps"]):
            rows = data["events"].copy()
            rows.pop(index)
            with self.assertRaises(evidence.Unrecorded):
                evidence.project(dict(data, events=rows))
        for index in range(len(data["steps"])):
            steps = data["steps"].copy()
            steps.pop(index)
            with self.assertRaises(lab.evidence.Unrecorded):
                lab.evidence.project(dict(data, steps=steps))
        with closing(lab.open_db(self.path)) as db:
            for _ in range(2):
                lab.ingest(db, self.source)
            self.assertEqual(lab.load(db), {trace.run: trace})
            self.assertEqual(db.execute("SELECT count(*) FROM accounts").fetchone()[0], 15)
            db.execute("UPDATE packages SET body='{}'")
            with self.assertRaises(lab.evidence.Unrecorded):
                lab.load(db)

    def test_missing_transition_preserves_old_value(self):
        trace = lab.evidence.read(self.source)[0]
        initial, replacement = lab.disposable(), lab.disposable()
        model = lab.Model(trace, "case@example.invalid", initial)
        model.state = "profile"
        fields = {"current-password": initial, "new-password": replacement,
                  "new-password-confirm": replacement}
        proof = trace.evidence.pop("change")
        with self.assertRaises(lab.evidence.Unrecorded):
            model.transition("change-password-submit", fields)
        self.assertEqual(model.password, initial)
        self.assertEqual(model.visited, [])
        trace.evidence["change"] = proof
        self.assertEqual(model.transition("change-password-submit", fields), "change")
        self.assertEqual(model.password, replacement)
        self.assertEqual(model.visited, [("profile", "change", proof)])

    def test_wrong_readback_cannot_verify(self):
        trace = lab.evidence.read(self.source)[0]
        original, pending = lab.disposable(), lab.disposable()
        account = "case@example.invalid"
        model = lab.Model(trace, account, original)
        with sync_playwright() as pw:
            browser = lab.launch(pw)
            ui = lab.OfflineBrowser(browser, model)
            try:
                with self.assertRaisesRegex(ValueError, "Saved replacement"):
                    lab.exercise(ui, account, original, pending, lambda: original)
                self.assertEqual(model.state, "change")
                self.assertEqual(model.password, pending)
                self.assertFalse(ui.requests)
            finally:
                ui.close()
                browser.close()

    def test_interruption_shortfall_resume(self):
        day = date.today()
        with closing(lab.open_db(self.path)) as db:
            trace = lab.ingest(db, self.source)
            screens = lab.load(db)
            self.assertEqual(db.execute("SELECT count(*) FROM accounts").fetchone()[0], 15)
            with db:
                db.execute("UPDATE accounts SET pending=? WHERE id IN (1,2)", (lab.seal(lab.disposable()),))
                db.execute("UPDATE accounts SET server=pending WHERE id=2")
                db.execute("""INSERT INTO attempts(day,account,result)
                              SELECT ?,id,'RUNNING' FROM accounts WHERE id IN (1,2)""", (day,))
        with sync_playwright() as pw, closing(lab.open_db(self.path)) as db:
            browser = lab.launch(pw)
            self.assertEqual(lab.run_one(db,browser,trace,day,3,mismatch=True), "UNRECORDED")
            self.assertEqual(db.execute("SELECT reason FROM gaps").fetchone()[0], "change rejection")
            self.assertEqual(lab.batch(db,browser,screens,day,stop_at=2), 2)
            self.assertEqual(db.execute("SELECT id FROM accounts WHERE pending IS NOT NULL").fetchall(), [(2,)])
            browser.close()
        with sync_playwright() as pw, closing(lab.open_db(self.path)) as db:
            browser = lab.launch(pw)
            self.assertEqual(lab.batch(db,browser,screens,day), 10)
            self.assertEqual(lab.batch(db,browser,screens,day), 10)
            self.assertEqual(db.execute("SELECT count(*) FROM steps WHERE destination='logout'").fetchone()[0], 10)
            self.assertEqual(db.execute("SELECT count(*) FROM attempts").fetchone()[0], 13)
            self.assertEqual(lab.batch(db,browser,screens,day,stop_at=15), 12)
            browser.close()
            for saved, server in db.execute("SELECT current,server FROM accounts WHERE last_verified IS NOT NULL"):
                self.assertEqual(lab.read(saved),lab.read(server))
                self.assertNotIn(lab.read(saved).encode(), (self.path/"controls.sqlite3").read_bytes())
