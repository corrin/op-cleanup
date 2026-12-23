import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import tag_results as app

K = "a"*26
V = "b"*26
T = app.timestamp("2026-01-01T00:00:00Z")
R = {K: (app.TAGS[0], T)}


class Tests(unittest.TestCase):
    def test_csv(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"sample.csv"
            head = "item_id,result,checked_at\n"
            line = f"{K},Login succeeded,{T.isoformat()}\n"
            path.write_text(head+line)
            self.assertEqual(app.read_results(path), R)
            for invalid in [line+line, line.replace("succeeded", "unknown"),
                            line.replace("+00:00", ""), line.rstrip()+",extra\n"]:
                path.write_text(head+invalid)
                with self.assertRaises(ValueError):
                    app.read_results(path)

    def test_refuse_unsafe_updates(self):
        for items in [{}, {K:(V,"LOGIN",T,["a,b"])}, {K:(V,"DOCUMENT",T,[])},
                      {K:(V,"PASSWORD",T.replace(year=2027),[])}]:
            with self.assertRaises(ValueError):
                app.plan(R,items)

    @patch("tag_results.subprocess.run")
    def test_sync(self, run):
        items = [dict(id=K, vault=dict(id=V), updated_at=T.isoformat(),
                      category="LOGIN", tags=["Team/Shared",app.TAGS[1],app.TAGS[2]])]
        def fake(args, **kwargs):
            if args[2] == "list":
                return SimpleNamespace(returncode=0, stdout=json.dumps(items))
            self.assertEqual(args, ["op","item","edit",K,"--vault",V,"--tags=Team/Shared,Login succeeded"])
            self.assertEqual(kwargs["stdout"], app.subprocess.DEVNULL)
            items[0]["tags"] = args[-1][7:].split(",")
            return SimpleNamespace(returncode=0)
        run.side_effect = fake
        app.sync(R,False)
        self.assertEqual(run.call_count,1)
        app.sync(R,True)
        app.sync(R,True)
        self.assertEqual(run.call_count,5)

    @patch("tag_results.edit")
    @patch("tag_results.snapshot")
    def test_reject_unverified(self, snapshot, edit):
        snapshot.return_value={K:(V,"PASSWORD",T,[])}
        with self.assertRaises(RuntimeError):
            app.sync(R,True)

    @patch("tag_results.subprocess.run")
    def test_empty(self, run):
        app.sync({},True)
        run.assert_not_called()
