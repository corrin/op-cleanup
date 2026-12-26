"""Validate private, semantic QA recordings before offline replay."""
import json
import re
from hashlib import sha256

from offline_controls import Recording, Unrecorded, Model, disposable, exercise
from rotation_patterns import compile_actions, chrome_actions
from rotation_operations import ACTIONS, FIELDS, OUTCOMES

ROLES = FIELDS | ACTIONS | OUTCOMES


def digest(data):
    return sha256(data).hexdigest()


def read(path):
    if path.suffix.lower() != ".json":
        raise Unrecorded("expected rotation/1 JSON")
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict) and "steps" in data and "format" not in data:
            data = compile_chrome(data["steps"])
            return sequence(data), data
        if isinstance(data, dict) and data.get("format") == "observations/1":
            data = compile_actions(data)
        if not isinstance(data, dict) or data.get("format") != "rotation/1":
            raise Unrecorded("missing observed controls and outcomes")
        return project(data), data
    except (OSError, TypeError, AttributeError, KeyError, IndexError, ValueError, StopIteration) as exc:
        raise Unrecorded("malformed recording") from exc


def project(data):
    if set(data) != {"format", "run", "site", "events", "screens", "steps"}:
        raise Unrecorded("recording fields")
    for key in ("run", "site"):
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", data[key]):
            raise Unrecorded("invalid label")
    rows, screens = data["events"], data["screens"]
    if not rows or rows[0][:2] != ["run", "start"] or rows[-1][:2] != ["run", "ok"]:
        raise Unrecorded("incomplete run")
    last = 0
    for stage, status, ms in rows:
        if (not re.fullmatch(r"[a-z0-9_-]+", stage) or not re.fullmatch(r"start|ok|[1-5][0-9]{2}", status)
                or type(ms) is not int or ms < last):
            raise Unrecorded("event sequence")
        last = ms
    for state, controls in screens.items():
        if (not re.fullmatch(r"[a-z0-9_-]+", state) or not isinstance(controls, list)
                or not controls or len(set(controls)) != len(controls)):
            raise Unrecorded("ambiguous screen")
        if set(controls) - ROLES:
            raise Unrecorded("new control pattern")
    steps, proof = {}, {}
    last = 0
    for src, action, branch, dst, index in data["steps"]:
        key = src, action, branch
        if (key in steps or action not in ACTIONS or action not in screens[src] or dst not in screens
                or type(index) is not int or not last <= index < len(rows)-1 or rows[index][1] != "ok"):
            raise Unrecorded("ambiguous or unsupported transition")
        last = index
        stage = rows[index][0]
        if stage in proof and proof[stage] != index:
            raise Unrecorded("ambiguous stage")
        proof[stage] = index
        steps[key] = dst, stage
    trace = Recording(data["run"], screens, steps, proof)
    audit = Audit(trace, "example.invalid", disposable())
    exercise(audit, audit.account, audit.password, disposable(), lambda: audit.password)
    if audit.visited != [(src, dst, index) for src, _, _, dst, index in data["steps"]]:
        raise Unrecorded("unmatched or out-of-order interaction")
    return trace


class Audit(Model):
    def fresh(self):
        self.state = self.entry()

    def controls(self):
        return set(self.recording.screens[self.state])

    def act(self, action, fields):
        if self.controls() & FIELDS != fields.keys() or action not in self.controls():
            raise Unrecorded("unsupported form pattern")
        self.state = self.transition(action, fields)



def compile_chrome(steps):
    from urllib.parse import urlsplit

    entry = next((step["url"] for step in steps if step["type"] == "navigate"
                  and urlsplit(step["url"]).hostname), "")
    start = urlsplit(entry)
    if not start.hostname or not re.fullmatch(r"[a-z0-9.-]+", start.hostname):
        raise Unrecorded("missing initial site")
    values, events = {}, []
    confirmation_pages = set()
    destination = None
    actions = list(chrome_actions(steps, entry))
    if not actions:
        raise Unrecorded("no recorded actions")
    for i, fields, action, edits in actions:
        for field, edit in zip(fields, edits, strict=True):
            value = edit.get("value")
            if not isinstance(value, str) or not value:
                raise Unrecorded(f"missing field at step {i}")
            key = {"identifier": "account", "current-password": "original",
                   "new-password": "replacement", "new-password-confirm": "replacement",
                   "password": "replacement" if "replacement" in values else "original"}[field]
            if values.setdefault(key, value) != value:
                raise Unrecorded("inconsistent form values")
        if action == "nav-confirm":
            confirmation_pages.add(destination)
        if action in {"login-submit", "nav-sign-out"} or i == actions[-1][0]:
            targets = [urlsplit(e["url"]) for e in steps[i-1].get("assertedEvents", [])
                       if e.get("type") == "navigation" and e.get("url")]
            if not targets or not targets[-1].hostname:
                raise Unrecorded(f"missing navigation at step {i}")
            destination = targets[-1].hostname, targets[-1].path
            if action == "login-submit" and destination == (start.hostname, start.path):
                raise Unrecorded(f"unrecognised login destination at step {i}")
        events.append([i, fields, action])
    if events[-1][2] not in {"nav-confirm", "nav-sign-out"} or destination in confirmation_pages:
        raise Unrecorded("missing final sign-out")
    if not {"original", "replacement", "account"} <= values.keys() or values["original"] == values["replacement"]:
        raise Unrecorded("inconsistent form values")
    return dict(format="sequence/1", site=start.hostname, events=events)


def sequence(data):
    screens, edges, proof = {}, {}, {}
    src = "login"
    changed = False
    for i, fields, action in data["events"]:
        if (type(i) is not int or i <= proof.get(src, 0) or not set(fields) <= FIELDS
                or action not in ACTIONS):
            raise Unrecorded("invalid action sequence")
        dst = f"s{i}"
        screens[src] = fields + [action]
        branch = ""
        if action == "login-submit":
            branch = "replacement" if changed else "original"
        elif action == "change-password-submit":
            branch = "matched"
            changed = True
        edges[src, action, branch] = dst, dst
        proof[dst] = i
        src = dst
    screens[src] = ["navigation"]
    run = digest(json.dumps(data, sort_keys=True).encode())[:16]
    trace = Recording(run, screens, edges, proof)
    audit = Audit(trace, "example.invalid", disposable())
    exercise(audit, audit.account, audit.password, disposable(), None, sequence_only=True)
    if len(audit.visited) != len(edges):
        raise Unrecorded("unmatched sequence")
    return trace
