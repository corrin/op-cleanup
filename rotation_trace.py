"""Check local Chrome DevTools exports without executing site scripts or recorded actions."""
import argparse
from collections import Counter
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


def inspect_exports(har, flow):
    entries = json.loads(har.read_text(encoding="utf-8-sig"))["log"]["entries"]
    steps = json.loads(flow.read_text(encoding="utf-8-sig"))["steps"]
    redirects = sum(300 <= e["response"]["status"] < 400 and e["response"]["status"] != 304 for e in entries)
    print(f"{len(entries)} requests, {redirects} redirects, {len(steps)} Recorder steps")
    scripts = {e["request"]["url"] for e in entries if e.get("_resourceType") == "script"}
    recorded = {e["request"]["url"] for e in entries
                if 200 <= e["response"]["status"] < 300 and e["response"]["content"].get("text")}
    print(f"Script URLs without a successful recorded body: {len(scripts - recorded)}")
    documents = {e["request"]["url"] for e in entries if e["request"]["method"] == "GET"
                 and e.get("_resourceType") == "document" and 200 <= e["response"]["status"] < 300}
    targets = list(dict.fromkeys(step["url"] for step in steps if step["type"] == "navigate"))
    if not targets or any(url not in documents or urlsplit(url).scheme not in ("http","https") for url in targets):
        raise ValueError("Missing matching GET document")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--disable-background-networking","--host-resolver-rules=MAP * ~NOTFOUND"])
        try:
            context = browser.new_context(offline=True,java_script_enabled=False,service_workers="block")
            context.route_from_har(har,not_found="abort",update=False)
            page = context.new_page()
            failed = Counter()

            def failure(request):
                reason = "blocked by CSP" if request.failure == "csp" else "request failed"
                body = "body recorded" if request.url in recorded else "no successful body"
                failed[request.resource_type, reason, body] += 1

            page.on("requestfailed", failure)
            for url in targets:
                response = page.goto(url,wait_until="load",timeout=10000)
                if not response or not response.ok or not response.body():
                    raise ValueError("Missing recorded document body")
            print(f"Loaded {len(targets)} recorded document(s) offline. No interaction or server outcome verified.")
            for (kind, reason, body), count in failed.items():
                print(f"{count} {kind} requests failed ({reason}, {body}).")
            if failed or scripts - recorded:
                raise ValueError("Incomplete resource coverage")
        finally:
            browser.close()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("har",type=Path)
    parser.add_argument("flow",type=Path)
    args=parser.parse_args()
    try:
        inspect_exports(args.har,args.flow)
    except Exception as error:
        # Browser errors can contain URLs and request details.
        raise SystemExit(f"INCOMPLETE ({type(error).__name__}). Check the HAR and matching Recorder JSON locally.") from None
