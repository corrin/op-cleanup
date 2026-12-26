import io
import json
from unittest import TestCase

import rotation_host as host


class LocalHelperTests(TestCase):
    def test_sites(self):
        self.assertEqual(host.website("https://id.example.com/login?token=secret#name"),
                         {"url": "https://id.example.com/login?token=secret#name", "domain": "example.com"})
        for raw in ["http://box:8080/a/b?x=1#p", "https://example.com:9443/users/private",
                    "http://[::1]:8081/console/", "http://legacy.example.com/"]:
            self.assertEqual(host.website(raw)["url"], raw)
        for site in ["javascript:alert(1)", "https://person@example.com"]:
            self.assertIsNone(host.website(site))
        for site in ["https://intranet", "https://10.0.0.1", "https://service.local"]:
            self.assertIsNone(host.website(site)["domain"])

    def test_credential_free_diagnostics(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as root:
            trace = host.Attempt(host.Path(root))
            trace.log("cli_read")
            trace.log("cli_read", "failed", host.subprocess.CalledProcessError(
                1, ["op","private-id"], output=b"credential", stderr=b"authorization timeout private-name"))
            trace.log("sdk_verify", "failed", ValueError("secret-url"))
            raw = trace.path.read_text()
            rows = list(map(json.loads, raw.splitlines()))
            self.assertEqual(len({row["attempt"] for row in rows}), 1)
            self.assertEqual(rows[1]["code"], "authorization_timeout")
            self.assertEqual(rows[2]["code"], "validation_failed")
            self.assertNotRegex(raw, "private|credential|secret-url")
            trace.path.write_bytes(b"x"*512000)
            trace.log("queue","ok")
            self.assertTrue(trace.path.with_suffix(".previous.jsonl").exists())
            self.assertEqual(json.loads(trace.path.read_text())["stage"], "queue")

    def test_framing(self):
        self.assertEqual(host.read_message(io.BytesIO(b"\x02\0\0\0{}")), {})
        with self.assertRaises(ValueError):
            host.read_message(io.BytesIO(b"\xff"*4))
