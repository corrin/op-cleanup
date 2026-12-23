"""Duplicate detection for the audit. Pure functions; audit.py does the I/O."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
import re
import zipfile

# 1Password launched in 2006. Imported items carry placeholder creation times
# such as 946713600 (2000-01-01), which say nothing about the password.
FIRST_REAL_TIME = 1136073600  # 2006-01-01 UTC

OUTCOMES = ("Login succeeded", "Login failed", "Automated check was unsuccessful")


def password_labels(stream):
    """Map item ID to a same-password label from `op item get - --format=json` output.

    The output is concatenated JSON objects, not an array. The label is the
    lowest item ID holding that password, so equal labels mean equal passwords
    and the label reveals nothing about the value. Items with no password get ''.
    Only the field with purpose PASSWORD counts: imported logins often carry a
    stray field labelled "password" holding unrelated form data.
    """
    values = {}
    decoder, pos = json.JSONDecoder(), 0
    while True:
        while pos < len(stream) and stream[pos].isspace():
            pos += 1
        if pos >= len(stream):
            break
        item, pos = decoder.raw_decode(stream, pos)
        values[item["id"]] = next((f.get("value") or "" for f in item.get("fields", [])
                                   if f.get("purpose") == "PASSWORD"), "")
    return labels(values)


def labels(values):
    """Turn {item id: password} into {item id: lowest item ID holding that password}; '' for none."""
    first = {}
    for key in sorted(values):
        if values[key]:
            first.setdefault(values[key], key)
    return {key: first[v] if v else "" for key, v in values.items()}


def history_facts(path):
    """Read password history from a 1PUX export without keeping any password.

    Returns {item id: {"pw": label, "pw_since": ISO time, "superseded": [ids]}}.
    pw is the same-password label password_labels gives, taken from the
    export's current passwords, so no live read is needed. pw_since is
    when the current password was set: the latest passwordHistory time (the
    moment the previous password was retired), else the item's createdAt, or
    None when that time is an import placeholder.
    superseded lists other items whose current password is one of this item's
    old passwords, so those copies hold a replaced password. 1PUX times are
    Unix seconds; a millisecond value fails in fromtimestamp rather than
    producing a wrong date.
    """
    with zipfile.ZipFile(path) as z:
        data = json.loads(z.read("export.data"))
    items = {}
    for account in data["accounts"]:
        for vault in account["vaults"]:
            for item in vault["items"]:
                if item["uuid"] in items:
                    raise ValueError("Item ID repeated across vaults")
                items[item["uuid"]] = item
    values, current = {}, {}
    for key, item in items.items():
        details = item.get("details", {})
        pw = next((f.get("value") for f in details.get("loginFields", [])
                   if f.get("designation") == "password"), None) or details.get("password") or ""
        values[key] = pw
        if pw:
            current.setdefault(pw, set()).add(key)
    same = labels(values)
    facts = {}
    for key, item in items.items():
        history = item.get("details", {}).get("passwordHistory", [])
        since = max([h["time"] for h in history] or [item["createdAt"]])
        old = {owner for h in history for owner in current.get(h["value"], ()) if owner != key}
        known = since >= FIRST_REAL_TIME
        facts[key] = {"pw": same[key],
                      "pw_since": datetime.fromtimestamp(since, timezone.utc).isoformat() if known else None,
                      "superseded": sorted(old)}
    return facts


def brand(title):
    """Return lookup words for a title: 'eBay - NZ' gives ['ebaynz', 'ebay'].

    Titles holding a domain or email give none: audit.py infers domain titles
    itself, and an email's local part is not a brand.
    """
    if re.search(r"[.@]", title):
        return []
    words = re.findall(r"[a-z0-9]+", title.casefold())
    return list(dict.fromkeys(w for w in ["".join(words)] + words[:1] if len(w) >= 3))


def match_title(item, sites):
    """Pick the site for a URL-less item from its title, or ''.

    sites maps each known site (example.co.nz) to the casefolded usernames seen
    there. A brand with several sites (ebay.com, ebay.co.nz) goes to the one
    sharing the item's username, else the one with the most entries.
    """
    by_label = defaultdict(list)
    for s in sites:
        by_label[s.split(".")[0]].append(s)
    user = item["username"].strip().casefold()
    for word in brand(item["title"]):
        options = by_label.get(word)
        if options:
            return max(options, key=lambda s: (user in sites[s], len(sites[s]), s))
    return ""


def outcome(item):
    return next((t for t in item.get("tags", []) if t in OUTCOMES), "")


def clusters(items):
    """Split one site's items into accounts by username.

    A blank-username item joins the one account holding its password. When
    that password appears under several usernames, the item is left alone:
    merging would fuse separate accounts. Blank items sharing a password with
    no named account form their own group.
    """
    groups = defaultdict(list)
    blank = []
    for item in items:
        user = item["username"].strip().casefold()
        (groups[user] if user else blank).append(item)
    for item in blank:
        pw = item.get("pw")
        owners = [u for u, g in groups.items() if pw and not u.startswith("\0") and any(i.get("pw") == pw for i in g)]
        groups[owners[0] if len(owners) == 1 else "\0" + (pw or item["id"])].append(item)
    return [g for g in groups.values() if len(g) > 1]


def plan(cluster):
    """Return {item id: (verdict, reason)} for one account's copies. Verdict is Keep, Delete or Decide."""
    ids = {i["id"] for i in cluster}
    stale = {s for i in cluster for s in i.get("superseded", []) if s in ids}
    # Password dates come from the 1PUX export. Without them only the item edit
    # date is available, and tag writes move that.
    dated = all(i.get("pw_since") for i in cluster)
    when = (lambda i: i["pw_since"]) if dated else (lambda i: i["updated"])
    newest = max(cluster, key=when)
    passed = [i for i in cluster if outcome(i) == "Login succeeded"]
    if not passed and outcome(newest) == "Login failed":
        return {i["id"]: ("Decide", "Newest copy failed to log in") for i in cluster}
    pool = passed or [i for i in cluster if outcome(i) != "Login failed"]
    pool = [i for i in pool if i["id"] not in stale] or pool
    pws = {i.get("pw") for i in cluster}
    if len(pws) == 1 and None not in pws and "" not in pws:
        keep = max(pool, key=lambda i: (bool(i["hosts"]), when(i)))
    else:
        keep = max(pool, key=lambda i: (when(i), bool(i["hosts"])))
    verdicts = {keep["id"]: ("Keep", "Logged in" if passed else "Newest" if keep is newest
                                   else "Newer password" if stale else "Has URL")}
    for i in cluster:
        if i is keep:
            continue
        if outcome(i) == "Login failed":
            verdicts[i["id"]] = ("Delete", "Login failed")
        elif i["id"] in stale:
            verdicts[i["id"]] = ("Decide", "Old password logged in") if outcome(i) == "Login succeeded" \
                else ("Delete", "Password replaced in another copy")
        elif not i.get("pw") or not keep.get("pw"):
            verdicts[i["id"]] = ("Decide", "Passwords not compared")
        elif i["pw"] == keep["pw"]:
            verdicts[i["id"]] = ("Delete", "Same password")
        elif passed:
            verdicts[i["id"]] = ("Delete", "Kept copy logged in")
        elif i.get("inferred") or keep.get("inferred"):
            verdicts[i["id"]] = ("Decide", "Site matched by title")
        elif not dated and any(outcome(j) for j in cluster):
            verdicts[i["id"]] = ("Decide", "Edit dates include tagging")
        else:
            verdicts[i["id"]] = ("Delete", "Older password")
    return verdicts


def merge(verdicts):
    """Combine one item's verdicts from several sites. Keep wins, so no site loses its only copy."""
    names = Counter(v for v, _ in verdicts)
    final = "Keep" if names["Keep"] else "Decide" if names["Decide"] else "Delete"
    return final, "; ".join(dict.fromkeys(r for v, r in verdicts if v == final))
