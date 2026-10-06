"""Controlled owner-only trial of Shiprocket's dashboard courier OTP operations.

Uses the encrypted session obtained through normal owner mobile-OTP login.
This is an operator research tool, not a public/customer endpoint. It cannot
create bookings, change addresses, or mark a pickup location verified.

  python3 scripts/shiprocket_dashboard_probe.py status
  python3 scripts/shiprocket_dashboard_probe.py request-courier-otp
  python3 scripts/shiprocket_dashboard_probe.py verify-courier-otp

Verification reads the real code interactively (or from stdin), never argv/files.
These observed dashboard endpoints are not a supported external API contract.
"""

import argparse
import fcntl
import getpass
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from cryptography.fernet import Fernet

BASE = "https://apiv2.shiprocket.co/v1/"


def now():
    return datetime.now(timezone.utc).isoformat()


def save(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2))
    temporary.chmod(0o600)
    temporary.replace(path)


def request(session, method, path, payload=None):
    # One attempt only. A lost response is not permission to send another OTP.
    body = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(BASE + path, data=body, headers=session["headers"], method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read()
    try:
        data = json.loads(raw)
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    return status, data


def result(status, data):
    # Do not copy arbitrary provider bodies/messages: they can echo contacts/code.
    verified = data.get("verified")
    provider_status = data.get("status")
    provider_code = data.get("status_code")
    return {"http_status": status,
        "verified": verified if type(verified) is bool else None,
        "provider_status": provider_status if type(provider_status) is bool
            or (type(provider_status) is int and 100 <= provider_status <= 599)
            or (type(provider_status) is str and provider_status in {"success", "error", "failed", "pending", "ok"}) else None,
        "provider_status_code": provider_code if type(provider_code) is int and 100 <= provider_code <= 599 else None}


def rejected(status, data):
    code = data.get("status_code", data.get("status"))
    return 400 <= status < 500 or bool(data.get("error") or data.get("errors")) \
        or data.get("success") is False or data.get("status") is False \
        or (type(code) is int and 400 <= code < 500) \
        or data.get("status") in ("error", "failed")


def run(args):
    os.umask(0o077)
    directory = args.session_dir
    session = json.loads(Fernet((directory / "owner-session.key").read_bytes())
        .decrypt((directory / "owner-session.enc").read_bytes()))
    with (directory / "courier-otp.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        status, account = request(session, "GET", "auth/login/user?is_web=1")
        if status != 200 or str(account.get("company_id")) != str(session["company_id"]):
            return {"state": "login_required", "http_status": status}
        # The trial can send only to this authenticated owner's actual number.
        phone = re.sub(r"\D", "", str(account.get("mobile") or ""))[-10:]
        if not re.fullmatch(r"[6-9][0-9]{9}", phone):
            return {"state": "owner_phone_unavailable"}
        path = directory / "courier-otp-trial.json"
        record = json.loads(path.read_text()) if path.exists() else {}
        identity = hashlib.sha256((str(session["company_id"]) + ":" + phone).encode()).hexdigest()
        if record and record.get("identity") != identity:
            return {"state": "identity_changed_review_required"}
        if args.action == "status":
            return {"state": record.get("state", "connected"), "account_verified": True,
                "owner_phone_last4": phone[-4:], "existing_trial": bool(record),
                "last_result": record.get("last_result")}
        if args.action == "request-courier-otp":
            if record:
                return {"state": record["state"], "request_reused": True,
                    "last_result": record.get("last_result")}
            record = {"identity": identity, "state": "request_unknown", "requested_at": now(),
                "scope": "owner_only_courier_otp_trial", "module": "1"}
            save(path, record)
            status, response = request(session, "POST", "settings/update/shipping-phone",
                {"phone": phone, "module": "1", "is_web": 1})
            record["last_result"] = result(status, response)
            if status >= 500:
                record["state"] = "request_unknown"
            elif status in (401, 403):
                record["state"] = "authentication_rejected"
            elif rejected(status, response):
                record["state"] = "request_rejected"
            elif status == 200 and type(response.get("verified")) is bool:
                record["state"] = "already_verified" if response["verified"] else "awaiting_code"
            else:
                record["state"] = "request_unknown"
            save(path, record)
            return {"state": record["state"], "owner_phone_last4": phone[-4:],
                "last_result": record["last_result"]}
        if record.get("state") != "awaiting_code":
            return {"state": record.get("state", "request_required"), "verification_attempted": False}
        code = getpass.getpass("Shiprocket courier-address code: ") if sys.stdin.isatty() else sys.stdin.readline().strip()
        if not re.fullmatch(r"[0-9]{6}", code):
            return {"state": "invalid_code_format", "verification_attempted": False}
        record["state"] = "verification_unknown"
        record["verification_started_at"] = now()
        save(path, record)
        status, response = request(session, "POST", "settings/confirm/otp",
            {"otp": code, "address_id": "", "module": "1"})
        # An HTTP success alone proves neither a valid code nor a verified address.
        if status >= 500:
            record["state"] = "verification_unknown"
        elif rejected(status, response) or response.get("verified") is False:
            record["state"] = "verification_rejected"
        elif status == 200 and response.get("verified") is True:
            record["state"] = "code_accepted"
        else:
            record["state"] = "verification_unknown"
        record["last_result"] = result(status, response)
        save(path, record)
        return {"state": record["state"], "last_result": record["last_result"],
            "pickup_location_modified": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("status", "request-courier-otp", "verify-courier-otp"))
    parser.add_argument("--session-dir", type=Path, default=Path("/var/lib/carboncraft-shiprocket"))
    args = parser.parse_args()
    try:
        print(json.dumps(run(args), indent=2))
    except BlockingIOError:
        raise SystemExit("Another verification operation is active")
    except Exception:
        # Full provider/network exception strings can contain secret request data.
        raise SystemExit("Probe stopped. Check the durable state before retrying; exception detail withheld.")
