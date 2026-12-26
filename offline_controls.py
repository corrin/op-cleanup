"""Offline control-level regression. No server, URL navigation or live credentials."""
import re
from dataclasses import dataclass
from secrets import token_hex


from rotation_operations import Unrecorded, OUTCOMES, choose, required_fields


@dataclass(frozen=True)
class Recording:
    run: str
    screens: dict
    steps: dict
    evidence: dict


class Model:
    """Local account state independent of the runner's expected replacement."""

    def __init__(self, recording, account, password):
        self.recording = recording
        self.account, self.password = account, password
        self.state = "login"
        self.old = None
        self.visited = []

    def entry(self):
        if self.old is not None and "fresh-login" in self.recording.screens:
            return "fresh-login"
        return "login"

    def transition(self, action, fields):
        branch = ""
        if "identifier" in fields and fields["identifier"] != self.account:
            raise Unrecorded("account mismatch")
        if "current-password" in fields and fields["current-password"] != self.password:
            raise Unrecorded("change rejection")
        if "password" in fields:
            if fields["password"] == self.password:
                branch = "original" if self.old is None else "replacement"
            elif self.old is not None and fields["password"] == self.old:
                branch = "previous"
            else:
                raise Unrecorded("unobserved login rejection")
        elif "new-password" in fields:
            new = fields["new-password"]
            if (new != fields.get("new-password-confirm", new)
                    or new == self.password or not re.fullmatch(r"T7![a-f0-9]{22}", new)):
                raise Unrecorded("change rejection")
            branch = "matched"

        edge = self.recording.steps.get((self.state, action, branch))
        if not edge:
            raise Unrecorded(self.state + " transition")
        target, stage = edge
        if stage not in self.recording.evidence or target not in self.recording.screens:
            raise Unrecorded(stage)
        self.visited.append((self.state, target, self.recording.evidence[stage]))
        if branch == "matched":
            self.old, self.password = self.password, new
        return target


def disposable():
    return "T7!" + token_hex(11)


def render(page, controls):
    # An inert projection of recorded controls, without the site's HTML or scripts.
    from html import escape
    content = []
    for name in controls:
        label = escape(name)
        if name.startswith("nav-") or name.endswith("-submit"):
            content.append(f'<button data-testid="{label}"></button>')
        elif name in OUTCOMES:
            content.append(f"<output>{label}</output>")
        else:
            content.append(f'<input data-testid="{label}" type=password>')
    page.set_content("".join(content))


class OfflineBrowser:
    def __init__(self, browser, model):
        self.browser, self.model = browser, model
        self.context = None
        self.requests = []

    @property
    def state(self):
        return self.model.state

    def close(self):
        if self.context:
            self.context.close()
            self.context = None

    def fresh(self):
        self.close()
        self.context = self.browser.new_context(offline=True, java_script_enabled=False, service_workers="block")
        self.context.route("**/*", lambda route: route.abort())
        self.context.on("request", lambda req: self.requests.append(req.resource_type))
        self.page = self.context.new_page()
        self.page.set_default_timeout(2000)
        self.show(self.model.entry())

    def show(self, state):
        if state not in self.model.recording.screens:
            raise Unrecorded(state)
        self.model.state = state
        render(self.page, self.model.recording.screens[state])

    def controls(self):
        return set(self.page.locator("[data-testid]").evaluate_all("els => els.map(e => e.dataset.testid)")) | set(
            self.page.locator("output").all_text_contents())

    def act(self, action, fields):
        for role, value in fields.items():
            self.page.get_by_test_id(role).fill(value)
        actual = {field.get_attribute("data-testid"): field.input_value()
                  for field in self.page.locator("input").all()}
        self.page.get_by_test_id(action).click()
        self.show(self.model.transition(action, actual))
        if self.requests:
            raise RuntimeError("Unexpected network request")


def exercise(ui, account, current, pending, record_change, mismatch=False, *, sequence_only=False):
    def perform(intent, terminal, password):
        seen = set()
        while ui.state not in seen:
            seen.add(ui.state)
            visible = ui.controls()
            action = choose(intent, visible)
            fields = required_fields(action, visible)
            values = {"identifier": account, "password": password, "current-password": current,
                      "new-password": pending, "new-password-confirm": current if mismatch else pending}
            ui.act(action, {field: values[field] for field in fields})
            if action == terminal:
                return
        raise Unrecorded("navigation loop")

    def login(password):
        perform("login", "login-submit", password)

    def logout():
        perform("logout", "nav-sign-out", None)
        if "nav-confirm" in ui.controls():
            ui.act("nav-confirm", {})
        expected = {"signed-out", "login-submit", "next-submit", "nav-login"}
        if sequence_only:
            expected.add("navigation")
        if not ui.controls().intersection(expected):
            raise Unrecorded("sign-out outcome")

    ui.fresh()
    login(current)
    perform("change", "change-password-submit", None)
    if sequence_only:
        logout()
        login(pending)
        logout()
        if "navigation" not in ui.controls():
            raise Unrecorded("missing final navigation")
        return
    if "changed" not in ui.controls():
        raise Unrecorded("change outcome")
    saved = record_change()
    if saved != pending:
        raise ValueError("Saved replacement did not match")
    signed_out = bool({"nav-sign-out", "nav-menu"} & ui.controls())
    if signed_out:
        logout()
    ui.fresh()
    login(current)
    if "rejected" not in ui.controls():
        raise Unrecorded("previous value rejection")
    login(saved)
    if not {"signed-in", "nav-menu", "nav-sign-out"} & ui.controls():
        raise Unrecorded("fresh sign-in outcome")
    if not signed_out:
        logout()
