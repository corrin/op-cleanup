"""Offline interaction checks on pinned HTML with disposable field markers."""
from hashlib import sha256
import os
from pathlib import Path
import unittest
from rotation_patterns import describe, Observer
from rotation_operations import controls, submission
from rotation_recording import read, Unrecorded
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

REVISION = "32e926277a1dd1df3bc4aa3656ee113d511682a1"
BASE = f"https://raw.githubusercontent.com/duckduckgo/duckduckgo-autofill/{REVISION}/test-forms/"
ROOT = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "RotationAssistant/offline/forms"
FILES = {
    "github_login.html": "3ab64217aaf10599cec34cea0b5289070d5ab0e15d1b0fc0427390e3e8097bce",
    "github_change-password.html": "dc3272a9b49b7bdf62ef06eef6d4f0540896768dcce18a0ee4b7fa8ace921858",
    "reddit_login.html": "11799205f6388a5a6393269f6ce957e87ff19c50b118edf8c1b0fb2c896fab38",
    "reddit_change-password.html": "961536b68d1fec3cda50ab5c53a0b679198f730403a36896ccbe5c77c26486ee",
}


def fetch():
    ROOT.mkdir(parents=True, exist_ok=True)
    for name, expected in FILES.items():
        with urlopen(BASE + name, timeout=15) as response:
            data = response.read()
        if sha256(data).hexdigest() != expected:
            raise ValueError(name)
        (ROOT / name).write_bytes(data)


class RecordedForms(unittest.TestCase):
    def check_form(self, name, count, reddit_path=None):
        source = ROOT / name
        if not source.exists():
            self.skipTest("UNRECORDED local fixture. Run python test_recorded_forms.py --fetch")
        data = source.read_bytes()
        self.assertEqual(sha256(data).hexdigest(), FILES[name])
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--disable-background-networking",
                                               "--host-resolver-rules=MAP * ~NOTFOUND"])
            try:
                page = browser.new_page(offline=True, java_script_enabled=False, service_workers="block")
                page.route("**/*", lambda route: route.abort())
                if reddit_path:
                    url = "https://www.reddit.com/" + reddit_path
                    page.route(url, lambda route: route.fulfill(
                        content_type="text/html", body=data,
                        headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'none'"}))
                    page.goto(url)
                    model = Path(__file__).with_name("rotation").joinpath("model.js").read_text(encoding="utf8")
                    functions = model[model.index("export function assistChange"):].replace("export function", "function")
                    call = ('signInSignal("offline", null)' if reddit_path == "login/" else
                            'assistChange(false, "reddit.com", "offline", null)')
                    signal = page.evaluate("() => {" + functions + "\nreturn " + call + "}")
                    if reddit_path == "login/":
                        self.assertEqual(signal, "password")
                    else:
                        self.assertEqual(page.locator("#password-rpl-modal-card").count(), 0)
                        self.assertIn(signal, ("unknown", "identity"), "Incomplete form cannot establish account identity")
                else:
                    page.set_content(data.decode(), wait_until="domcontentloaded")
                annotated = page.locator("[data-manual-scoring]:visible")
                expected = annotated.evaluate_all(
                    "fields => fields.map(f => f.getAttribute('data-manual-scoring'))")
                self.assertEqual(len(expected), count)
                fields = page.locator("input:is([type=text],[type=email],[type=password]):visible:enabled").all()
                pattern = controls({"fields": [describe(field) for field in fields]})
                self.assertEqual(pattern, ["identifier", "password", "login-submit"] if count == 2 else
                                 ["current-password", "new-password", "new-password-confirm", "change-password-submit"])
                names = {"identifier": "username", "password": "password", "current-password": "password.current",
                         "new-password": "password.new", "new-password-confirm": "password.new"}
                roles = [names[role] for role in pattern[:-1]]
                if pattern[-1] == "login-submit":
                    expected = [role.replace("password.current", "password") for role in expected]
                self.assertEqual(roles, expected)
                options = page.locator("button:visible,input[type=submit]:visible,[role=button]:visible,a[href]:visible").all()
                candidates = [option for option in options if submission(pattern[-1], describe(option))]
                self.assertEqual(len(candidates), 1)
                submit = candidates[0]
                self.assertIsNotNone(submit.get_attribute("data-manual-submit"))
                self.assertEqual(page.url, url if reddit_path else "about:blank")
                markers = {"username": "case@example.invalid", "password": "old-test-value", "password.current": "old-test-value",
                           "password.new": "new-test-value"}
                for field, role in zip(fields, roles, strict=True):
                    field.fill(markers[role])
                self.assertEqual([field.input_value() for field in annotated.all()],
                                 [markers[role] for role in expected])
                with TemporaryDirectory() as folder:
                    path = Path(folder) / "observation.json"
                    observer = Observer(path, "sample", "form")
                    def trial():
                        submit.click(trial=True)
                        raise StopIteration

                    with self.assertRaises(StopIteration):
                        observer.observe(submit, fields, trial, None)
                    for value in markers.values():
                        self.assertNotIn(value, path.read_text(encoding="utf8"))
                    with self.assertRaisesRegex(Unrecorded, "action 1 missing outcome"):
                        read(path)
            finally:
                browser.close()

    def test_github_sign_in(self):
        self.check_form("github_login.html", 2)

    def test_github_change(self):
        self.check_form("github_change-password.html", 3)

    def test_reddit_sign_in(self):
        self.check_form("reddit_login.html", 2, "login/")

    def test_reddit_fields_without_account_context(self):
        self.check_form("reddit_change-password.html", 3, "settings/")


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--fetch"]:
        fetch()
    else:
        unittest.main()
