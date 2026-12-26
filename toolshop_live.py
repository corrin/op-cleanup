"""One disposable Toolshop registration, rotation and fresh sign-in with the real SDK."""
import asyncio
import os
import re
from pathlib import Path
from secrets import token_hex
from urllib.parse import urlsplit

from playwright.async_api import async_playwright, expect

from rotation_host import Attempt, failure_code
from rotation_sdk_check import check


SITE = "https://www.practicesoftwaretesting.com"


class Toolshop:
    def __init__(self, browser, attempt):
        self.browser = browser
        self.attempt = attempt
        self.email = f"rotation-{token_hex(10)}@example.com"
        self.folder = attempt.path.parent / "captures" / attempt.id
        self.context = None

    async def open(self, path):
        if self.context:
            await self.context.close()
        self.context = await self.browser.new_context(record_video_dir=self.folder)
        self.context.set_default_timeout(20000)
        self.page = await self.context.new_page()
        self.field = self.page.get_by_test_id
        await self.page.goto(SITE + path, wait_until="domcontentloaded")

    async def submit(self, button, endpoint):
        def matches(response):
            url = urlsplit(response.url)
            return (url.hostname == "api.practicesoftwaretesting.com" and url.path == "/users/" + endpoint
                    and response.request.method == "POST")
        async with self.page.expect_response(matches) as response:
            await self.field(button).click()
        result = await response.value
        self.attempt.log("toolshop_" + endpoint, str(result.status))
        return result

    async def register(self, original):
        with self.attempt.operation("toolshop_registration"):
            await self.open("/auth/register")
            await self.field("country").select_option("US")
            for name, value in {
                "first-name": "Test", "last-name": "Rotation", "dob": "1990-01-01",
                "postal_code": "10001", "house_number": "42", "street": "Example Street",
                "city": "New York", "state": "New York", "phone": "2125550142",
                "email": self.email, "password": original,
            }.items():
                await self.field(name).fill(value)
            result = await self.submit("register-submit", "register")
            if result.status != 201:
                raise ValueError("Registration failed")
            await self.page.wait_for_url(SITE + "/auth/login")
        with self.attempt.operation("toolshop_initial_login"):
            await self.login(original)

    async def login(self, password, rejected=False):
        await self.field("email").fill(self.email)
        await self.field("password").fill(password)
        result = await self.submit("login-submit", "login")
        if rejected:
            if result.status != 401:
                raise ValueError("Expected credential rejection")
            await expect(self.page.get_by_text(re.compile("invalid email or password", re.I))).to_be_visible()
            return
        if result.status != 200:
            raise ValueError("Login failed")
        await self.page.wait_for_url(SITE + "/account")
        await expect(self.field("nav-menu")).to_contain_text("Test Rotation")

    async def change(self, old, new):
        with self.attempt.operation("toolshop_change"):
            await self.field("nav-menu").click()
            await self.field("nav-my-profile").click()
            await expect(self.field("email")).to_have_value(self.email)
            await self.field("current-password").fill(old)
            await self.field("new-password").fill(new)
            await self.field("new-password-confirm").fill(new)
            result = await self.submit("change-password-submit", "change-password")
            if result.status != 200:
                raise ValueError("Password change failed")
            await expect(self.page.get_by_role("alert").filter(has_text="Your password is successfully updated")).to_be_visible()

    async def verify(self, original, saved):
        with self.attempt.operation("toolshop_old_rejected"):
            await self.open("/auth/login")
            await self.login(original, rejected=True)
        with self.attempt.operation("toolshop_saved_login"):
            await self.login(saved)
        with self.attempt.operation("toolshop_logout"):
            await self.field("nav-menu").click()
            await self.field("nav-sign-out").click()
            await self.page.wait_for_url(SITE + "/auth/login")


async def main(attempt):
    async with async_playwright() as pw:
        pw.selectors.set_test_id_attribute("data-test")
        browser = await pw.chromium.launch()
        site = Toolshop(browser, attempt)
        try:
            await check(attempt, site)
        except Exception as exc:
            import traceback
            print(type(exc).__name__, [frame.lineno for frame in traceback.extract_tb(exc.__traceback__)
                                      if frame.filename == __file__])
            raise
        finally:
            if site.context:
                await site.context.close()
            await browser.close()


if __name__ == "__main__":
    attempt = Attempt(Path(os.environ["LOCALAPPDATA"]) / "RotationAssistant")
    print("Toolshop run", attempt.id, flush=True)
    try:
        with attempt.operation("toolshop_run"):
            asyncio.run(main(attempt))
    except Exception as error:
        raise SystemExit(f"INCOMPLETE {attempt.id} ({failure_code(error)})") from None
    print("PASS", attempt.id)
