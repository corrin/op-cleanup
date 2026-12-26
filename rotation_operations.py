"""Shared semantic operations for local recording analysis and inert replay."""
import re


class Unrecorded(Exception):
    pass


def words(text):
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower()).strip()


def classify(text, rules):
    label = words(text)
    for role, pattern in rules:
        if re.search(r"\b(?:" + pattern + r")\b", label):
            return role
    raise Unrecorded("unknown control pattern")


BUTTONS = [
    ("change-password-submit", r"change password submit|save password|update password"),
    ("nav-password", r"change password"),
    ("nav-menu", r"text menu"),
    ("nav-sign-out", r"sign ?out|log ?out"),
    ("nav-security", r"security"),
    ("nav-menu", r"account menu|profile menu"),
    ("login-submit", r"log ?in|sign ?in"),
    ("nav-settings", r"profile|settings|preferences"),
    ("nav-password", r"password"),
    ("nav-menu", r"menu|avatar|account"),
    ("nav-link", r"drawer.*\ba\b|list item label"),
]
FIELD_RULES = [
    ("new-password-confirm", r"confirm\w*|repeat|retype|verify"),
    ("new-password", r"new|replacement"),
    ("current-password", r"current|old|existing"),
    ("password", r"password|passwd"),
    ("identifier", r"e ?mail|user ?name|identifier|login"),
]


FIELDS = {role for role, _ in FIELD_RULES}
ACTIONS = {role for role, _ in BUTTONS} | {"next-submit", "verify-submit", "nav-confirm", "nav-login"}
OUTCOMES = {"changed", "rejected", "signed-in", "signed-out", "navigation"}


def form(fields, button="", *, managing=False, previous=None):
    """Interpret one form. A lone current-password field depends on the active task."""
    if len(set(fields)) != len(fields):
        raise Unrecorded("ambiguous fields")
    if not fields:
        action = classify(button, BUTTONS)
        if action == previous == "nav-sign-out":
            action = "nav-confirm"
        return [], action
    if "new-password" in fields:
        fields = ["current-password" if f == "password" else f for f in fields]
        action = "change-password-submit"
    elif fields == ["identifier"]:
        action = "next-submit"
    elif managing and len(fields) == 1 and fields[0] in {"password", "current-password"}:
        fields, action = ["current-password"], "verify-submit"
    else:
        fields = ["password" if f == "current-password" else f for f in fields]
        action = "login-submit"
    if len(set(fields)) != len(fields) or set(fields) != required_fields(action, set(fields)):
        raise Unrecorded("unsupported form pattern")
    if button and not submission(action, button):
        raise Unrecorded("unrecognised form action")
    return fields, action


def submission(action, label):
    text = words(label)
    if re.search(r"\b(cancel|forgot|close|sign in with|continue with|sign up)\b", text):
        return False
    hints = {
        "login-submit": r"log ?in|sign ?in|continue",
        "next-submit": r"next|continue",
        "verify-submit": r"verify|confirm|continue|next",
        "change-password-submit": r"save|update|change password|primary",
    }
    return bool(re.search(r"\b(submit|" + hints[action] + r")\b", text))


def required_fields(action, visible):
    if action == "next-submit":
        return {"identifier"}
    if action == "verify-submit":
        return {"current-password"}
    if action == "login-submit":
        return {"password"} | (visible & {"identifier"})
    if action == "change-password-submit":
        return {"new-password"} | (visible & {"current-password", "new-password-confirm"})
    return set()


def controls(action, **context):
    fields = [classify(label, FIELD_RULES) for label in action["fields"]]
    fields, button = form(fields, action.get("button", ""), **context)
    return fields + [button]


def operation_keys(trace):
    for src, action, _ in trace.steps:
        yield action, tuple(sorted(FIELDS.intersection(trace.screens[src])))


# Equal-priority choices require more evidence. The expected edge is private to the model.
PRIORITY = {
    "login": ({"login-submit", "next-submit"}, {"nav-login"}),
    "change": ({"change-password-submit", "verify-submit"}, {"nav-password"},
               {"nav-security"}, {"nav-settings"}, {"nav-menu", "nav-link"}),
    "logout": ({"nav-sign-out"}, {"nav-menu"}),
}


def choose(intent, visible):
    for group in PRIORITY[intent]:
        options = visible & group
        if len(options) > 1:
            raise Unrecorded("ambiguous " + intent + " controls")
        if options:
            return next(iter(options))
    raise Unrecorded("missing " + intent + " controls")
