import json
import tempfile
import unittest
import zipfile
from pathlib import Path
import dupes


def item(id, user="me@x.nz", pw="p1", updated="2024-01-01", hosts=("ebay.com",), tags=(), title="eBay"):
    return dict(id=id, username=user, pw=pw, updated=updated, hosts=list(hosts), tags=list(tags), title=title)


class Tests(unittest.TestCase):
    def test_password_labels_hide_values(self):
        objs = [dict(id="c", fields=[dict(label="password", value="form junk"),
                                     dict(purpose="PASSWORD", value="secret")]),
                dict(id="a", fields=[dict(purpose="PASSWORD", value="secret")]),
                dict(id="b", fields=[dict(purpose="PASSWORD", value="other")]),
                dict(id="d", fields=[dict(purpose="PASSWORD", value="")])]
        labels = dupes.password_labels("\n".join(json.dumps(o, indent=1) for o in objs))
        self.assertEqual(labels, {"a": "a", "c": "a", "b": "b", "d": ""})

    def test_history_facts(self):
        def entry(id, pw, history=(), created=1500000000):
            return dict(uuid=id, createdAt=created, updatedAt=1700000000, details=dict(
                loginFields=[dict(designation="password", value=pw)],
                passwordHistory=[dict(value=v, time=t) for v, t in history]))
        data = dict(accounts=[dict(vaults=[dict(items=[
            entry("old", "p1"),
            entry("new", "p2", [("p1", 1600000000), ("p0", 1550000000)]),
            dict(uuid="pwd", createdAt=1400000000, details=dict(password="p0")),
            entry("imported", "p9", created=946713600)])])])
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"x.1pux"
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("export.data", json.dumps(data))
            facts = dupes.history_facts(path)
        self.assertEqual(facts["new"], {"pw": "new", "pw_since": "2020-09-13T12:26:40+00:00", "superseded": ["old", "pwd"]})
        self.assertEqual(facts["old"], {"pw": "old", "pw_since": "2017-07-14T02:40:00+00:00", "superseded": []})
        self.assertEqual(facts["pwd"]["pw"], "pwd")
        self.assertIsNone(facts["imported"]["pw_since"])
        self.assertNotIn("p1", json.dumps(facts))

    def test_history_beats_tagging_dates(self):
        c = [dict(item("old", pw="p1", updated="2026-12-01", tags=["Automated check was unsuccessful"]), pw_since="2017-01-01"),
             dict(item("new", pw="p2", updated="2024-01-01"), pw_since="2020-01-01")]
        self.assertEqual(dupes.plan(c), {"new": ("Keep", "Newest"), "old": ("Delete", "Older password")})

    def test_replaced_password_deleted_even_if_newer_edit(self):
        c = [item("old", pw="p1", updated="2026-01-01"), dict(item("new", pw="p2", updated="2020-01-01"), superseded=["old"])]
        self.assertEqual(dupes.plan(c), {"new": ("Keep", "Newer password"),
                                         "old": ("Delete", "Password replaced in another copy")})

    def test_title_match(self):
        sites = {"ebay.com": {"me@x.nz", "a", "b"}, "ebay.co.nz": {"work@y.nz"}, "bnz.co.nz": set()}
        self.assertEqual(dupes.match_title(item("1", hosts=(), title="Ebay"), sites), "ebay.com")
        self.assertEqual(dupes.match_title(item("1", user="work@y.nz", hosts=(), title="eBay - NZ"), sites), "ebay.co.nz")
        self.assertEqual(dupes.match_title(item("1", hosts=(), title="BNZ"), sites), "bnz.co.nz")
        self.assertEqual(dupes.match_title(item("1", hosts=(), title="Bank"), sites), "")
        self.assertEqual(dupes.match_title(item("1", hosts=(), title="ebay@me.com"), sites), "")

    def test_same_password_keeps_copy_with_url(self):
        c = [item("a", updated="2025-01-01", hosts=()), item("b")]
        self.assertEqual(dupes.plan(c), {"b": ("Keep", "Has URL"), "a": ("Delete", "Same password")})

    def test_newer_password_kept(self):
        c = [item("old", pw="p1", updated="2019-01-01"), item("new", pw="p2", updated="2024-01-01")]
        self.assertEqual(dupes.plan(c), {"new": ("Keep", "Newest"), "old": ("Delete", "Older password")})

    def test_newest_failed_needs_decision(self):
        c = [item("old", pw="p1", updated="2019-01-01"),
             item("new", pw="p2", updated="2024-01-01", tags=["Login failed"])]
        self.assertEqual({v for v, _ in dupes.plan(c).values()}, {"Decide"})

    def test_tagged_dates_need_decision(self):
        c = [item("old", pw="p1", updated="2019-01-01"),
             item("new", pw="p2", tags=["Automated check was unsuccessful"])]
        self.assertEqual(dupes.plan(c)["old"], ("Decide", "Edit dates include tagging"))

    def test_title_match_never_auto_deletes_different_password(self):
        c = [item("old", pw="p1", updated="2019-01-01"), dict(item("new", pw="p2", hosts=()), inferred=True)]
        self.assertEqual(dupes.plan(c)["old"], ("Decide", "Site matched by title"))

    def test_success_tag_beats_newer(self):
        c = [item("old", pw="p1", updated="2019-01-01", tags=["Login succeeded"]), item("new", pw="p2")]
        self.assertEqual(dupes.plan(c), {"old": ("Keep", "Logged in"), "new": ("Delete", "Kept copy logged in")})

    def test_unchecked_passwords_need_decision(self):
        c = [item("a", pw=None, updated="2019-01-01"), item("b", pw=None)]
        self.assertEqual(dupes.plan(c)["a"], ("Decide", "Passwords not compared"))

    def test_clusters(self):
        items = [item("a"), item("b", user="ME@x.nz "), item("c", user="other", pw="p2"),
                 item("d", user="", pw="p1"), item("e", user="", pw="zz")]
        self.assertEqual([[i["id"] for i in c] for c in dupes.clusters(items)], [["a", "b", "d"]])
        ambiguous = [item("a"), item("c", user="other"), item("d", user="", pw="p1")]
        self.assertEqual(dupes.clusters(ambiguous), [])

    def test_merge_keep_wins(self):
        self.assertEqual(dupes.merge([("Delete", "Same password"), ("Keep", "Newest")]), ("Keep", "Newest"))
        self.assertEqual(dupes.merge([("Delete", "Same password"), ("Decide", "x")]), ("Decide", "x"))


if __name__ == "__main__":
    unittest.main()
