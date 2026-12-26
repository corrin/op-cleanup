"""Native messaging host for the rotation side panel."""
import asyncio
from contextlib import contextmanager
from datetime import datetime, timezone
from time import monotonic
from secrets import token_hex
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import struct
import sys
from urllib.parse import urlsplit

from onepassword import (Secrets, PasswordRecipeRandom, PasswordRecipeRandomInner, ItemField, ItemFieldType)
from onepassword import Client, DesktopAuth, DesktopSessionExpiredException, AuthExpiredException, RateLimitExceededException
from onepassword.types import AutofillBehavior, ItemCategory, ItemState, ItemListFilter
from publicsuffix2 import get_sld, get_tld


def website(raw):
    try:
        url = urlsplit(raw)
        host = (url.hostname or "").encode("idna").decode().lower()
        if url.scheme not in ("http", "https") or not host or url.username is not None:
            return None
        domain = get_sld(host, strict=True)
        if (not domain or domain == get_tld(host, strict=True)
                or domain.endswith((".arpa", ".onion", ".local", ".internal"))
                or not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", domain)):
            domain = None
        return dict(url=raw, domain=domain)
    except (ValueError, UnicodeError):
        return None


def summary(item):
    sites = []
    for entry in item.websites:
        site = website(entry.url)
        if entry.autofill_behavior == AutofillBehavior.NEVER:
            continue
        if site:
            site["subdomains"] = entry.autofill_behavior == AutofillBehavior.ANYWHEREONWEBSITE
        if site and site not in sites:
            sites.append(site)
    return dict(id=item.id, title=item.title, sites=sites,
                modified=item.updated_at.replace(tzinfo=item.updated_at.tzinfo or timezone.utc).isoformat())


CATEGORIES = (ItemCategory.LOGIN, ItemCategory.PASSWORD)


VERSION = "1.8.6"


def failure_code(exc):
    # Exception strings can contain CLI arguments, vault data and authentication details.
    if isinstance(exc, RateLimitExceededException):
        return "rate_limited"
    if isinstance(exc, PermissionError):
        return "access_denied"
    if isinstance(exc, ValueError) and str(exc) in ("pending","conflict","identity","site","missing_password","save","stage"):
        return str(exc)
    if isinstance(exc, subprocess.CalledProcessError):
        error = (exc.stderr or b"").lower()
        for pattern, code in [(b"incorrect passcode", "incorrect_passcode"),
                              (b"incorrect password", "incorrect_password"),
                              (b"authorization timeout", "authorization_timeout"),
                              (b"denied", "access_denied"), (b"invalid json", "invalid_json"),
                              (b"not found", "not_found"), (b"cancel", "cancelled")]:
            if pattern in error:
                return code
        return "cli_error"
    if isinstance(exc, (DesktopSessionExpiredException, AuthExpiredException)):
        return "session_expired"
    if isinstance(exc, subprocess.TimeoutExpired):
        return "cli_timeout"
    if isinstance(exc, FileNotFoundError):
        return "missing_file"
    if isinstance(exc, json.JSONDecodeError):
        return "invalid_response"
    if isinstance(exc, KeyError):
        return "missing_field"
    if isinstance(exc, ValueError):
        return "validation_failed"
    return "operation_failed"


class Attempt:
    session = token_hex(8)

    def __init__(self, root):
        self.path = root / "rotation.jsonl"
        self.id = token_hex(6)
        self.start = monotonic()
        self.stage = "request"

    def log(self, stage, outcome="start", error=None):
        self.stage = stage
        row = dict(utc=datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                   version=VERSION, session=self.session, attempt=self.id, elapsed_ms=round((monotonic()-self.start)*1000),
                   stage=stage, outcome=outcome)
        if error is not None:
            row["code"] = failure_code(error)
            if isinstance(error, subprocess.CalledProcessError):
                row["exit"] = error.returncode
        try:
            if self.path.exists() and self.path.stat().st_size >= 512000:
                self.path.replace(self.path.with_suffix(".previous.jsonl"))
            with self.path.open("a", encoding="utf8") as stream:
                stream.write(json.dumps(row)+"\n")
        except OSError:
            print("Rotation diagnostic write failed", file=sys.stderr)

    @contextmanager
    def operation(self, name):
        self.log(name)
        try:
            yield
        except Exception as error:
            self.log(name,"failed",error)
            raise
        else:
            self.log(name,"ok")


def activate_login(account, vault, item_id, attempt, nonce):
    def invoke(command, *args, payload=None):
        result = subprocess.run(
            [str(Path(os.environ["LOCALAPPDATA"]) / "Microsoft/WinGet/Links/op.exe"),
             "item", command, item_id, "--vault", vault, "--account", account,
             "--format", "json", *args], input=json.dumps(payload).encode() if payload else b"",
            capture_output=True, timeout=100, check=True)
        data = json.loads(result.stdout)
        if data["id"] != item_id or data["vault"]["id"] != vault:
            raise ValueError("Item mismatch")
        return data

    with attempt.operation("cli_read"):
        send({"progress":"cli_read","nonce":nonce})
        original = invoke("get", "--include-archive")
    if original.get("state") == "ARCHIVED":
        with attempt.operation("cli_activate"):
            send({"progress":"cli_activate","nonce":nonce})
            invoke("edit", payload=dict(original, state="ACTIVE"))

    return next((f.get("value") for f in original.get("fields", []) if f.get("id") == "username"), None)


PENDING = "Pending Reddit password"


def generate_password(attempt):
    with attempt.operation("sdk_generate"):
        return Secrets.generate_password(PasswordRecipeRandom(parameters=PasswordRecipeRandomInner(
            includeDigits=True, includeSymbols=True, length=24))).password


async def stage_password(client, item, attempt):
    generated = generate_password(attempt)
    item.fields.append(ItemField(id=token_hex(12), title=PENDING,
                                 fieldType=ItemFieldType.CONCEALED, value=generated))
    with attempt.operation("sdk_pending_write"):
        saved = await client.items.put(item)
        candidate, = [f for f in saved.fields if f.title == PENDING]
        if candidate.value != generated or candidate.field_type != ItemFieldType.CONCEALED:
            raise ValueError("stage")
    return saved, generated


async def save_password(client, item, password, pending, attempt):
    key = item.vault_id, item.id
    candidate, = pending
    password.value = candidate.value
    item.fields.remove(candidate)
    with attempt.operation("sdk_password_write"):
        await client.items.put(item)
    with attempt.operation("sdk_password_readback"):
        saved = await client.items.get(*key)
        if (saved.vault_id, saved.id) != key or not any(
                f.id == "password" and f.value == candidate.value for f in saved.fields):
            raise ValueError("save")
    return saved


async def reddit_change(client, request, staged, restored, attempt):
    key = request["vault"], request["id"]
    with attempt.operation("sdk_get"):
        item = await client.items.get(*key)
    if (item.vault_id, item.id) != key or item.category != ItemCategory.LOGIN:
        raise ValueError("Unexpected login")
    passwords = [f for f in item.fields if f.id == "password" and f.value]
    if not passwords:
        raise ValueError("missing_password")
    password, = passwords
    pending = [f for f in item.fields if f.title == PENDING]
    if request["action"] == "prepare":
        if pending:
            raise ValueError("pending")
        if not any(urlsplit(s["url"]).hostname == "www.reddit.com" or
                   (s["domain"] == "reddit.com" and s["subdomains"]) for s in summary(item)["sites"]):
            raise ValueError("site")
        username = next((f.value for f in item.fields if f.id == "username" and f.value), restored.get(key))
        if not username or username.lower().removeprefix("u/") != request["user"].lower():
            raise ValueError("identity")
        current = password.value
        saved, generated = await stage_password(client, item, attempt)
        staged[key] = (request["token"], saved.version)
        return dict(current=current, replacement=generated)
    if staged.get(key) != (request["token"], item.version):
        raise ValueError("conflict")
    saved = await save_password(client, item, password, pending, attempt)
    del staged[key]
    return dict(overview=summary(saved))


async def inventory(client, request, personal, attempt):
    if request.get("action") == "check" and isinstance(request.get("vault"), str):
        with attempt.operation("sdk_list_items"):
            items = await client.items.list(request["vault"])
        match = next((item for item in items
                      if item.id == request["id"] and item.state == ItemState.ACTIVE
                      and item.category in CATEGORIES), None)
        yield dict(check=request["nonce"], overview=summary(match) if match else None)
    elif request == {"action":"list"}:
        with attempt.operation("sdk_list_vaults"):
            vaults = await client.vaults.list()
        if not vaults or len({v.id for v in vaults}) != len(vaults):
            raise ValueError("Invalid vault list")
        rows = []
        batch = set(personal["batch"]) if personal else set()
        states = ItemListFilter(content={"active": True, "archived": bool(batch)})
        for vault in vaults:
            with attempt.operation("sdk_list_items"):
                items = await client.items.list(vault.id, states)
            if sum(i.state == ItemState.ACTIVE for i in items) != vault.active_item_count:
                raise ValueError("Incomplete vault inventory")
            for i in items:
                archived = i.state == ItemState.ARCHIVED and i.id in batch
                if (not archived and i.state != ItemState.ACTIVE) or i.category not in CATEGORIES:
                    continue
                row = dict(summary(i), vault=vault.id, archived=archived)
                if not row["sites"] and (archived or i.category == ItemCategory.PASSWORD):
                    continue
                if archived and personal.get("activate") == [vault.id, i.id]:
                    row["canActivate"] = True
                rows.append(row)
        # Chrome caps each native message at 1 MiB.
        for offset in range(0, len(rows), 100):
            yield dict(rows=rows[offset:offset+100])
        yield dict(done=True, count=len(rows))
    else:
        raise ValueError("Unknown request")


def read_message(stream):
    header = stream.read(4)
    if not header:
        return None
    size, = struct.unpack("<I", header)
    if size > 4096:
        raise ValueError("Oversized request")
    return json.loads(stream.read(size))


def send(data):
    body = json.dumps(data).encode()
    if len(body) > 1024 * 1024:
        raise ValueError("Oversized response")
    sys.stdout.buffer.write(struct.pack("<I", len(body)) + body)
    sys.stdout.buffer.flush()


async def serve():
    root = Path(os.environ["LOCALAPPDATA"]) / "RotationAssistant"
    config = json.loads((root / "host.json").read_text(encoding="utf-8-sig"))
    if sys.argv[1] not in config["allowed_origins"]:
        return
    account = (root / "account.txt").read_text(encoding="utf-8")
    scope = hashlib.sha256(account.encode()).hexdigest()
    path = root / (scope + ".rotation.json")
    personal = json.loads(path.read_text("utf8")) if path.exists() else None
    staged, restored = {}, {}
    client = None
    while (request := read_message(sys.stdin.buffer)) is not None:
        attempt = Attempt(root)
        if client is None:
            attempt.log("sdk_authorize")
            try:
                client = await Client.authenticate(DesktopAuth(account),
                                                   "Password Rotation Assistant", VERSION)
            except Exception as error:
                attempt.log("sdk_authorize", "failed", error)
                send({"error": "authorization"})
                return
            attempt.log("sdk_authorize","ok")
            send({"authorized": True})
        if request.get("action") == "reddit_event" and request.get("stage") in (
                "opened", "identity", "unknown", "error", "away", "alert", "submitted", "rejected", "success",
                "incorrect_password", "signin_observed", "signin_unconfirmed"):
            attempt.log("reddit_" + request["stage"], "observed")
            continue
        if request.get("action") == "activate":
            attempt.log("activation_request")
            pair = [request["vault"], request["id"]]
            if not personal or personal.get("activate") != pair or pair[1] not in personal["batch"]:
                attempt.log("activation_request","denied")
                raise ValueError("Unexpected item")
            try:
                restored[tuple(pair)] = activate_login(account, *pair, attempt, request["nonce"])
            except Exception as error:
                send({"check": request["nonce"], "overview": None, "failed": attempt.stage,
                      "code": failure_code(error), "attempt": attempt.id})
                continue
            request["action"] = "check"
        if request.get("action") in ("prepare", "commit"):
            stage = request["action"]
            attempt.log(stage)
            try:
                result = await reddit_change(client, request, staged, restored, attempt)
            except Exception as error:
                step = attempt.stage
                attempt.log(stage, "failed", error)
                code = step if step=="sdk_password_readback" else failure_code(error)
                result = dict(failed=code, attempt=attempt.id)
            else:
                attempt.log(stage, "ok")
            send(dict(check=request["nonce"], **result))
            continue
        stage = "queue" if request.get("action") == "list" else "active_check"
        attempt.log(stage)
        try:
            async for response in inventory(client, request, personal, attempt):
                if "done" in response:
                    response["scope"] = scope
                if "done" in response or "check" in response:
                    attempt.log(stage, "inactive" if response.get("overview", True) is None else "ok")
                send(response)
        except Exception as error:
            attempt.log(stage, "failed", error)
            raise


if __name__ == "__main__":
    try:
        asyncio.run(serve())
    except (DesktopSessionExpiredException, AuthExpiredException):
        send({"error": "authorization"})
    except FileNotFoundError:
        send({"error": "setup"})
    except Exception:
        send({"error": "inventory"})
