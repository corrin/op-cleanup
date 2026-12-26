"""Run one live save and readback on a temporary private 1Password login."""
import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path
from secrets import token_hex

from onepassword import Client, DesktopAuth, ItemCategory, ItemCreateParams, ItemField, ItemFieldType, VaultType

import rotation_host as host


@asynccontextmanager
async def temporary_login(attempt):
    with attempt.operation("sdk_authorize"):
        account = (attempt.path.parent / "account.txt").read_text(encoding="utf8")
        client = await Client.authenticate(DesktopAuth(account), "Rotation Assistant SDK check", host.VERSION)
    with attempt.operation("sdk_list_vaults"):
        vault, = [v for v in await client.vaults.list() if v.vault_type == VaultType.PERSONAL]
    original = host.generate_password(attempt)
    with attempt.operation("sdk_test_create"):
        login = await client.items.create(ItemCreateParams(
            vaultId=vault.id, category=ItemCategory.LOGIN, title="Rotation SDK check " + token_hex(4),
            fields=[ItemField(id="password", title="password", fieldType=ItemFieldType.CONCEALED,
                              value=original)]))
    key = vault.id, login.id
    try:
        yield client, login, original
    finally:
        with attempt.operation("sdk_test_cleanup"):
            await client.items.delete(*key)


async def check(attempt, site=None):
    async with temporary_login(attempt) as (client, login, original):
        key = login.vault_id, login.id
        if site:
            await site.register(original)
        staged, replacement = await host.stage_password(client, login, attempt)
        with attempt.operation("sdk_get"):
            item = await client.items.get(*key)
            password, = [f for f in item.fields if f.id == "password"]
            pending, = [f for f in item.fields if f.title == host.PENDING]
            if (item.version != staged.version or password.value != original
                    or replacement == original or pending.value != replacement):
                raise ValueError("stage")
        if site:
            await site.change(password.value, pending.value)
        saved = await host.save_password(client, item, password, [pending], attempt)
        with attempt.operation("sdk_test_verify"):
            if any(f.title == host.PENDING for f in saved.fields):
                raise ValueError("pending")
        if site:
            await site.verify(original, next(f.value for f in saved.fields if f.id == "password"))


if __name__ == "__main__":
    attempt = host.Attempt(Path(os.environ["LOCALAPPDATA"]) / "RotationAssistant")
    try:
        with attempt.operation("sdk_test"):
            asyncio.run(check(attempt))
    except Exception as error:
        raise SystemExit(f"INCOMPLETE {attempt.id} ({host.failure_code(error)})") from None
    print(f"PASS {attempt.id} - temporary login updated, verified and removed.")
