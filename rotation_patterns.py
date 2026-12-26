"""Compile value-free Playwright QA observations into inert control recordings."""
import json
import re
from time import monotonic

from rotation_operations import Unrecorded, controls, words, BUTTONS, classify


def describe(locator):
    return locator.evaluate("""e => [e.type, e.autocomplete, e.name, e.id,
        e.getAttribute('data-test'), e.getAttribute('aria-label'), e.placeholder,
        ...Array.from(e.labels || [], l => l.innerText),
        e.tagName === 'INPUT' ? '' : e.innerText].filter(Boolean).join(' ')""")


class Observer:
    """Wrap an existing QA action and its wait for the settled result."""

    def __init__(self, path, site, run):
        self.path = path
        self.data = dict(format="observations/1", site=site, run=run, actions=[])
        self.started = monotonic()
        self.contexts = []

    def observe(self, button, fields, perform, outcome, *, alternatives=()):
        context = button.page.context
        if context not in self.contexts:
            self.contexts.append(context)
        action = dict(context=self.contexts.index(context), button=describe(button),
                      fields=[describe(field) for field in fields])
        if alternatives:
            action["alternatives"] = [describe(other) for other in alternatives]
        self.data["actions"].append(action)
        self.path.write_text(json.dumps(self.data), encoding="utf8")
        perform()
        action.update(result=outcome.inner_text(), ms=round((monotonic()-self.started)*1000))
        self.path.write_text(json.dumps(self.data), encoding="utf8")


def compile_actions(data):
    actions = data["actions"]
    screens, steps, events = {}, [], [["run", "start", 0]]
    state, context, managing = "login", 0, False
    markers = []
    for i, action in enumerate(actions, 1):
        if not action.get("result"):
            raise Unrecorded(f"action {i} missing outcome")
        try:
            roles = controls(action, managing=managing and not action["context"],
                             previous=steps[-1][1] if steps else None)
            extra = [classify(label, BUTTONS) for label in action.get("alternatives", [])]
        except Unrecorded as exc:
            raise Unrecorded(f"action {i} {exc}") from exc
        if action["context"] != context:
            if context or action["context"] != 1 or not {"changed", "signed-out"}.intersection(markers):
                raise Unrecorded(f"action {i} unexpected session boundary")
            screens[state] = markers
            state, context, markers = "fresh-login", 1, []
        screen = markers + roles[:-1] + sorted([roles[-1], *extra])
        if screens.setdefault(state, screen) != screen:
            raise Unrecorded(f"action {i} inconsistent screen")
        result = words(action["result"])
        button, branch, markers = roles[-1], "", []
        if re.search(r"\b(not|failed|unable|error|cannot|unsuccessful)\b", result):
            raise Unrecorded(f"action {i} conflicting outcome")
        if button == "login-submit":
            if context and re.search(r"invalid|incorrect|wrong", result):
                branch, markers = "previous", ["rejected"]
            elif re.search(r"\b(sign ?out|log ?out|my account|dashboard|signed in)\b", result):
                branch, markers = ("replacement" if context else "original"), ["signed-in"]
            else:
                raise Unrecorded(f"action {i} unknown sign-in outcome")
            managing = True
        elif button == "change-password-submit":
            if not re.search(r"\bpassword (?:has been |was |is )?(?:successfully )?(?:changed|updated|reset)\b", result):
                raise Unrecorded(f"action {i} unknown change outcome")
            branch, markers = "matched", ["changed"]
        elif button == "nav-sign-out":
            if not re.search(r"\b(sign ?in|log ?in|signed out|logged out)\b", result):
                raise Unrecorded(f"action {i} unknown sign-out outcome")
            markers = ["signed-out"]
        target = f"s{i}"
        events.append([target, "ok", action["ms"]])
        steps.append([state, button, branch, target, i])
        state = target
    screens[state] = markers
    events.append(["run", "ok", events[-1][2]])
    return dict(format="rotation/1", site=data["site"], run=data["run"],
                screens=screens, steps=steps, events=events)


def chrome_actions(steps, entry):
    """Group field edits by the following click. Source indices are one-based."""
    inputs = {json.dumps(s["selectors"]) for s in steps if s["type"] == "change" and s.get("selectors")}
    pending, previous, managing = [], None, False
    for i, step in enumerate(steps, 1):
        kind = step["type"]
        selectors = step.get("selectors", [])
        if kind == "change":
            pending.append(step)
            continue
        if kind in {"setViewport", "keyDown", "keyUp"} or (kind == "navigate" and not previous):
            continue
        if kind == "navigate" and step["url"] == entry and previous in {"nav-sign-out", "nav-confirm"}:
            roles = ["nav-login"]
        elif kind == "click":
            if json.dumps(selectors) in inputs:
                continue
            try:
                roles = controls(dict(fields=[str(f["selectors"]) for f in pending], button=str(selectors)),
                                 managing=managing, previous=previous)
            except Unrecorded as exc:
                hints = []
                for j, later in enumerate(steps[i:], i + 1):
                    if later["type"] == "click":
                        try:
                            hints.append(f"{classify(str(later.get('selectors', [])), BUTTONS)}@{j}")
                        except Unrecorded:
                            continue
                raise Unrecorded(f"step {i} {exc}. Later controls " + ", ".join(hints)) from exc
        else:
            raise Unrecorded(f"unclassified action at step {i}")
        previous = roles[-1]
        if previous in {"login-submit", "nav-sign-out"}:
            managing = previous == "login-submit"
        yield i, roles[:-1], previous, pending
        pending = []
    if pending:
        raise Unrecorded("incomplete form")
