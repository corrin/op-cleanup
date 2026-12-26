"""Observe public entry pages or replay their control metadata offline."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit

from playwright.sync_api import TimeoutError as PlaywrightTimeout, sync_playwright

ROOT = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "RotationAssistant" / "offline" / "entry"
PAGES = {
    "reddit": "https://www.reddit.com/login/",
    "github": "https://github.com/.well-known/change-password",
    "adobe": "https://account.adobe.com/security",
}
# Keep field semantics only. URLs can contain sign-in state even before a user types.
CONTROLS = """() => Array.from(document.querySelectorAll('input,button'), el => {
    if (!el.getClientRects().length || el.disabled) return null;
    const hint = el.autocomplete;
    return [el.type, ['username','email','current-password','new-password'].includes(hint) ? hint : ''];
}).filter(Boolean)"""


def observe(browser, site):
    context = browser.new_context(service_workers="block")
    evidence = dict(site=site, observed=datetime.now(timezone.utc).isoformat(),
                    documents=[], failures=[], controls=[])
    try:
        page = context.new_page()

        def response(r):
            if r.request.resource_type == "document" and r.frame == page.main_frame:
                evidence["documents"].append([urlsplit(r.url).hostname, r.status])

        def failed(request):
            if request.resource_type in ("script", "document"):
                evidence["failures"].append([urlsplit(request.url).hostname,
                                              request.resource_type, request.failure])

        page.on("response", response)
        page.on("requestfailed", failed)
        page.on("pageerror", lambda err: evidence["failures"].append(["script", err.name]))
        page.goto(PAGES[site], wait_until="domcontentloaded", timeout=30000)
        try:
            page.locator('input:is([type=text],[type=email],[type=password]):visible').first.wait_for(timeout=15000)
        except PlaywrightTimeout:
            evidence["failures"].append(["visible fields", "timeout"])
        evidence["controls"] = page.evaluate(CONTROLS)
    except Exception as error:
        evidence["failures"].append(["navigation", type(error).__name__])
    finally:
        context.close()
    return evidence


def classify(data):
    documents = data["documents"]
    if documents and documents[-1][1] == 403:
        return "ACCESS_DENIED"
    if not documents or documents[-1][1] != 200:
        return "NAVIGATION_FAILED"
    host = documents[-1][0]
    domain = urlsplit(PAGES[data["site"]]).hostname.split(".")[-2:]
    if not host or host.split(".")[-2:] != domain:
        return "UNEXPECTED_DESTINATION"
    controls = data["controls"]
    if not controls:
        return "NO_CONTROLS"
    identity = any(t == "email" or hint in ("username", "email") for t, hint in controls)
    password = any(t == "password" and hint == "current-password" for t, hint in controls)
    if identity and password and ["submit", ""] in controls:
        return "SIGN_IN_FORM"
    if identity and not any(t == "password" for t, _ in controls):
        return "IDENTIFIER_ONLY"
    return "UNRECOGNISED"


def save(data):
    folder = ROOT / data["site"]
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (data["observed"].replace(":", "-") + ".json")
    with path.open("x", encoding="utf8") as stream:
        json.dump(data, stream, indent=2)


def latest(site):
    path = max((ROOT / site).glob("*.json"), default=None)
    if path is None:
        return None
    data = json.loads(path.read_text(encoding="utf8"))
    if data["site"] != site:
        raise ValueError("Wrong site in capture")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observe", choices=PAGES,
                        help="Contact one public entry page without signing in")
    args = parser.parse_args()
    if args.observe:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                save(observe(browser, args.observe))
            finally:
                browser.close()
    incomplete = False
    for site in [args.observe] if args.observe else PAGES:
        data = latest(site)
        state = classify(data) if data else "UNRECORDED"
        print(site, state, data["failures"] if data else [])
        incomplete |= state not in ("SIGN_IN_FORM", "IDENTIFIER_ONLY") or bool(data["failures"])
    return int(incomplete)


if __name__ == "__main__":
    sys.exit(main())
