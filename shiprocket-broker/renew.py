"""Normal seller email/password UI renewal with the genuine verified device.

No CAPTCHA substitution, MFA bypass, password/OTP logs, or plaintext state files.
The browser's normal login response is accepted only after an owner identity read.
"""
import json
import os
from pathlib import Path

from cryptography.fernet import Fernet

AUTH_KEYS = {"satellizer_token", "ngStorage-USER", "adkrityToken"}


def renew_session(directory: Path):
    # Import only during renewal; OTP request handling does not need a browser.
    from playwright.sync_api import sync_playwright
    from broker import atomic_json, provider_request

    cipher = Fernet((directory / "owner-session.key").read_bytes())
    read = lambda name: json.loads(cipher.decrypt((directory / name).read_bytes()))
    login, state, old_session = read("owner-login.enc"), read("owner-browser.enc"), read("owner-session.enc")
    if str(login["company_id"]) != str(old_session["company_id"]):
        return False
    cookies = [{key: value for key, value in cookie.items()
        if key in {"name", "value", "domain", "path", "expires", "httpOnly", "secure", "sameSite"}}
        for cookie in state["cookies"] if cookie["name"] not in AUTH_KEYS]
    origins = [{"origin": origin["origin"], "localStorage": [item for item in origin.get("localStorage", [])
        if item["name"] not in AUTH_KEYS]} for origin in state["origins"]]
    with sync_playwright() as driver:
        # Reuse the exact Chromium major version of the legitimate device trial.
        executable = os.environ.get("SHIPROCKET_BROWSER_EXECUTABLE",
            "/root/.cache/ms-playwright/chromium-1243/chrome-linux64/chrome")
        browser = driver.chromium.launch(headless=True,
            **({"executable_path": executable} if Path(executable).is_file() else {}))
        try:
            context = browser.new_context(storage_state={"cookies": cookies, "origins": origins})
            # Preserve genuine device/session storage but remove expired auth entries.
            for origin in state["origins"]:
                entries = {item["name"]: item["value"] for item in origin.get("sessionStorage", [])
                    if item["name"] not in AUTH_KEYS}
                context.add_init_script("""((value) => { if (location.origin === value.origin) {
                    for (const [key, entry] of Object.entries(value.entries)) sessionStorage.setItem(key, entry);
                } })(%s);""" % json.dumps({"origin": origin["origin"], "entries": entries}))
            page = context.new_page()
            page.goto("https://app.shiprocket.in/newlogin", wait_until="domcontentloaded", timeout=45000)
            page.locator('a:has(img[alt="email"])').click(timeout=15000)
            page.locator('input[placeholder="Enter your Email ID"]').fill(login["email"])
            page.locator('input[placeholder="Enter Password"]').fill(login["password"])
            # The site's normal UI obtains and submits its genuine CAPTCHA token.
            with page.expect_response(lambda response: response.url.split("?")[0]
                    == "https://apiv2.shiprocket.co/v1/auth/login", timeout=45000) as event:
                page.get_by_role("button", name="Continue", exact=True).click(timeout=15000)
            response = event.value
            data = response.json()
            token = data.get("token") or (data.get("user") or {}).get("token")
            if response.status != 200 or not isinstance(token, str) or len(token) < 20 \
                    or data.get("forced_mfa") or data.get("mfa_required"):
                return False
            session = dict(old_session, headers=dict(old_session["headers"], Authorization="Bearer " + token),
                verified_by="normal_preserved_device_password_login")
            status, account = provider_request(session, "GET", "auth/login/user?is_web=1")
            if status != 200 or str(account.get("company_id")) != str(login["company_id"]) \
                    or str(account.get("email", "")).casefold() != login["email"].casefold():
                return False
            saved = context.storage_state()
            saved["origins"] = [{**origin, "sessionStorage": page.evaluate(
                "Object.entries(sessionStorage).map(([name,value])=>({name,value}))")}
                if origin["origin"] == page.url.split("/", 3)[0] + "//" + page.url.split("/", 3)[2]
                else origin for origin in saved["origins"]]
            # Encrypted atomic replacement keeps credentials out of browser argv/files.
            for name, value in (("owner-browser.enc", saved), ("owner-session.enc", session)):
                temporary = directory / (name + ".tmp")
                temporary.write_bytes(cipher.encrypt(json.dumps(value).encode()))
                temporary.chmod(0o600)
                temporary.replace(directory / name)
            atomic_json(directory / "broker-renewal-status.json", {"state": "connected"})
            return True
        except Exception:
            return False
        finally:
            browser.close()
