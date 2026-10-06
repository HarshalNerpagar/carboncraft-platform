"""Private seller-session bridge. No public routes, shipment APIs, or OTP logs."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import hmac
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography.fernet import Fernet

BASE = "https://apiv2.shiprocket.co/v1/"
TERMINAL = {"verified", "already_verified", "expired", "rejected", "attempts_exhausted"}
UNCERTAIN = {"unknown", "request_started", "resend_started", "verify_started", "phone_confirmed", "activate_started"}


def atomic_json(path: Path, value):
    temporary = path.with_suffix(".tmp")
    with temporary.open("w") as stream:
        os.chmod(temporary, 0o600)
        json.dump(value, stream)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)
    descriptor = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def provider_request(session, method, path, payload=None):
    body = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(BASE + path, data=body, headers=session["headers"], method=method)
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            status, raw = response.status, response.read(2_000_000)
    except urllib.error.HTTPError as error:
        status, raw = error.code, error.read(2_000_000)
    try:
        data = json.loads(raw)
    except ValueError:
        data = {}
    return status, data if isinstance(data, dict) else {}


def application_status(data):
    code = data.get("status_code", data.get("status"))
    if isinstance(code, str) and code.isascii() and code.isdigit() and len(code) <= 3:
        return int(code)
    return code if type(code) is int else None


def positive(status, data):
    """Only the observed literal boolean confirmation permits activation."""
    code = application_status(data)
    return status == 200 and data.get("verified") is True and not rejected(status, data) \
        and not (type(code) is int and code >= 400)


def confirmed(status, data):
    # The actual dashboard handleVerifyOtp explicitly branches on res.success.
    # Its literal success:true is accepted only for the confirm/otp operation.
    code = application_status(data)
    return status == 200 and ("verified" not in data or data["verified"] is True) and not rejected(status, data) \
        and not (type(code) is int and code >= 400) \
        and (data.get("verified") is True or data.get("success") is True)


def rejected(status, data):
    code = application_status(data)
    return 400 <= status < 500 or bool(data.get("error") or data.get("errors")) \
        or data.get("success") is False or data.get("status") is False \
        or (type(code) is int and 400 <= code < 500) \
        or data.get("status") in ("error", "failed")


def code_requested(status, data):
    """The dashboard opens OTP entry on HTTP success, not verified:false.

    This permits code entry only. It provides no phone ownership proof and
    cannot activate a location; confirmation plus exact readback still does.
    """
    code = application_status(data)
    return status == 200 and not rejected(status, data) and not positive(status, data) \
        and not (type(code) is int and code >= 400)


def send_receipt(status, data):
    """Persist contract diagnostics only; never provider bodies or OTPs."""
    code = application_status(data)
    diagnostic_code = code if code in (0, 1) or code is not None and 100 <= code <= 599 else None
    return {"http_status": status, "application_status": diagnostic_code,
        "has_verified_flag": "verified" in data,
        "verified": data.get("verified") if type(data.get("verified")) is bool else None,
        "success": data.get("success") if type(data.get("success")) is bool else None,
        "has_error": bool(data.get("error") or data.get("errors"))}


class Broker:
    def __init__(self, directory: Path, transport=provider_request, renew=None, clock=time.time):
        self.directory, self.transport, self.renew, self.clock = directory, transport, renew, clock
        self.thread_lock = threading.RLock()
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)

    @contextmanager
    def locked(self):
        with self.thread_lock, (self.directory / "broker.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def load(self):
        path = self.directory / "broker-journal.json"
        return json.loads(path.read_text()) if path.exists() else {"active": None, "records": {}}

    def save(self, journal):
        atomic_json(self.directory / "broker-journal.json", journal)

    def session(self):
        cipher = Fernet((self.directory / "owner-session.key").read_bytes())
        return json.loads(cipher.decrypt((self.directory / "owner-session.enc").read_bytes()))

    def identity(self, session):
        status, data = self.transport(session, "GET", "auth/login/user?is_web=1")
        return status == 200 and str(data.get("company_id")) == str(session["company_id"]), status

    def connected(self, journal):
        if journal.get("renewal_running"):
            if self.clock() - journal.get("last_renewal_at", 0) < 180:
                return None
            # A process restart cannot leave a permanent phantom renewal lease.
            journal["renewal_running"] = False
            self.save(journal)
        session = self.session()
        valid, status = self.identity(session)
        if valid:
            return session
        # Never rotate the session while a customer's challenge is active.
        if journal.get("active") or status not in (401, 403) or not self.renew:
            return None
        if self.clock() - journal.get("last_renewal_at", 0) < 600:
            return None
        journal["last_renewal_at"] = self.clock()
        journal["renewal_running"] = True
        self.save(journal)
        threading.Thread(target=self.background_renew, daemon=True, name="seller-renewal").start()
        # Renewal never leaves a customer request waiting or sends a late OTP.
        return None

    def background_renew(self):
        with (self.directory / "broker-auth.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return
            valid = False
            try:
                valid = bool(self.renew(self.directory))
                if valid:
                    valid, _ = self.identity(self.session())
            except Exception:
                pass
            finally:
                with self.locked():
                    journal = self.load()
                    journal["renewal_running"] = False
                    self.save(journal)
                    atomic_json(self.directory / "broker-renewal-status.json",
                        {"state": "connected" if valid else "login_required", "checked_at": self.clock()})

    def lookup(self, session, record):
        for page in range(1, 21):
            status, data = self.transport(session, "GET",
                f"settings/company/pickup-address?per_page=500&page={page}")
            if status != 200 or rejected(status, data):
                return None
            locations = data.get("data", {}).get("shipping_address", [])
            if not isinstance(locations, list):
                return None
            for location in locations:
                if str(location.get("id")) != str(record["location_id"]):
                    continue
                return location if str(location.get("company_id")) == str(session["company_id"]) \
                    and str(location.get("phone")) == record["phone"] \
                    and location.get("pickup_location") == record["pickup_location"] else None
            pagination = data.get("meta", {}).get("pagination", {})
            if page >= int(pagination.get("last_page", 1)):
                break
        return None

    def answer(self, record, state=None):
        state = state or record["state"]
        if state in UNCERTAIN:
            state = "unknown"
        return {"state": state, "verified": state in {"verified", "already_verified"},
            "retry_after": max(0, int(record.get("expires", 0) - self.clock())) if state == "busy" else 0}

    def expire(self, journal):
        identity = journal.get("active")
        if identity:
            record = journal["records"][identity]
            # Ambiguous mutations remain locked until operator reconciliation.
            if record["state"] not in UNCERTAIN and record["expires"] <= self.clock():
                if record["state"] not in TERMINAL:
                    record["state"] = "expired"
                journal["active"] = None
                self.save(journal)

    def status(self):
        with self.locked():
            journal = self.load()
            self.expire(journal)
            if journal.get("renewal_running") and self.clock() - journal.get("last_renewal_at", 0) < 180:
                return {"state": "renewing", "verified": False, "active_challenge": False, "blocked_unknown": False}
            session = self.session()
            valid, _ = self.identity(session)
            return {"state": "connected" if valid else "login_required", "verified": valid,
                "active_challenge": bool(journal.get("active")),
                "blocked_unknown": bool(journal.get("active") and
                    journal["records"][journal["active"]]["state"] in UNCERTAIN)}

    def request(self, payload):
        challenge = str(uuid.UUID(payload["challenge_id"]))
        if type(payload["location_id"]) is not int or payload["location_id"] < 1 \
                or not re.fullmatch(r"[6-9][0-9]{9}", payload["phone"]) \
                or not re.fullmatch(r"[0-9a-f]{64}", payload["address_digest"]) \
                or not isinstance(payload["pickup_location"], str) or not 1 <= len(payload["pickup_location"]) <= 100:
            raise ValueError("Invalid challenge")
        expiry = datetime.fromisoformat(payload["expires_at"].replace("Z", "+00:00"))
        if expiry.tzinfo is None:
            raise ValueError("Invalid expiry")
        immutable = {key: payload[key] for key in ("location_id", "phone", "pickup_location", "address_digest")}
        with self.locked():
            journal = self.load()
            self.expire(journal)
            existing = journal["records"].get(challenge)
            if existing:
                if any(existing[key] != value for key, value in immutable.items()):
                    return {"state": "rejected", "verified": False, "retry_after": 0}
                return self.answer(existing)
            if not self.clock() < expiry.timestamp() <= self.clock() + 610:
                raise ValueError("Invalid expiry")
            if journal.get("active"):
                return self.answer(journal["records"][journal["active"]], "busy")
            if self.clock() - journal.get("last_send_at", 0) < 60:
                return {"state": "busy", "verified": False,
                    "retry_after": int(60 - (self.clock() - journal["last_send_at"])) + 1}
            session = self.connected(journal)
            if not session:
                return {"state": "login_required", "verified": False, "retry_after": 0}
            record = dict(immutable, state="request_started", expires=expiry.timestamp(), attempts=0,
                sends=1, resends={})
            location = self.lookup(session, record)
            if location is None:
                return {"state": "rejected", "verified": False, "retry_after": 0}
            journal["records"][challenge] = record
            if location.get("phone_verified") == 1:
                record["state"] = "already_verified"
                self.save(journal)
                return self.answer(record)
            journal["active"], journal["last_send_at"] = challenge, self.clock()
            self.save(journal)
            try:
                status, data = self.transport(session, "POST", "settings/update/shipping-phone",
                    {"phone": record["phone"], "module": "1", "is_web": 1})
            except Exception:
                record["state"] = "unknown"
                self.save(journal)
                return self.answer(record)
            record["send_receipt"] = send_receipt(status, data)
            if status >= 500:
                record["state"] = "unknown"
            elif rejected(status, data):
                record["state"] = "login_required" if status in (401, 403) else "rejected"
            elif code_requested(status, data):
                record["state"] = "awaiting_code"
            elif positive(status, data):
                # Existing phone proof must still be applied to the exact location.
                record["state"] = "phone_confirmed"
                self.save(journal)
                return self.activate(journal, challenge, session)
            else:
                record["state"] = "unknown"
            if record["state"] in TERMINAL or record["state"] == "login_required":
                journal["active"] = None
            self.save(journal)
            return self.answer(record)

    def resend(self, payload):
        challenge = str(uuid.UUID(payload["challenge_id"]))
        nonce = str(uuid.UUID(payload["resend_id"]))
        with self.locked():
            journal = self.load()
            self.expire(journal)
            record = journal["records"].get(challenge)
            if record is None:
                return {"state": "rejected", "verified": False, "retry_after": 0}
            # Reusing a durable nonce can never cause a second SMS. Current unsafe
            # or terminal state takes precedence over a stale successful send.
            if nonce in record.get("resends", {}):
                if record["state"] in UNCERTAIN or record["state"] in TERMINAL:
                    return self.answer(record)
                return self.answer(record, record["resends"][nonce])
            if journal.get("active") != challenge or record["state"] not in {"awaiting_code", "code_rejected"}:
                return self.answer(record) if record["state"] in UNCERTAIN or record["state"] in TERMINAL \
                    else {"state": "rejected", "verified": False, "retry_after": 0}
            if record.get("sends", 1) >= 3:
                return {"state": "rejected", "verified": False, "retry_after": 0}
            elapsed = self.clock() - journal.get("last_send_at", 0)
            if elapsed < 60:
                return {"state": "busy", "verified": False, "retry_after": int(60 - elapsed) + 1}
            session = self.connected(journal)
            if not session:
                return self.answer(record, "login_required")
            if self.lookup(session, record) is None:
                return self.answer(record, "rejected")
            record.setdefault("resends", {})[nonce] = "resend_started"
            record["sends"] = record.get("sends", 1) + 1
            record["state"] = "resend_started"
            journal["last_send_at"] = self.clock()
            self.save(journal)
            try:
                # Re-request the account-bound stored phone; the provider's GET
                # resend operation is unbound and is deliberately not used.
                status, data = self.transport(session, "POST", "settings/update/shipping-phone",
                    {"phone": record["phone"], "module": "1", "is_web": 1})
            except Exception:
                record["state"] = record["resends"][nonce] = "unknown"
                self.save(journal)
                return self.answer(record)
            record["send_receipt"] = send_receipt(status, data)
            if positive(status, data):
                record["state"] = "phone_confirmed"
                self.save(journal)
                result = self.activate(journal, challenge, session)
                record["resends"][nonce] = record["state"]
                self.save(journal)
                return result
            if status >= 500 or not rejected(status, data) and not code_requested(status, data):
                record["state"] = record["resends"][nonce] = "unknown"
            elif rejected(status, data):
                # A known rejected resend does not invalidate the original code.
                record["state"] = "awaiting_code"
                record["resends"][nonce] = "login_required" if status in (401, 403) else "rejected"
                self.save(journal)
                return self.answer(record, record["resends"][nonce])
            else:
                record["state"] = record["resends"][nonce] = "awaiting_code"
            self.save(journal)
            return self.answer(record)

    def activate(self, journal, challenge, session):
        record = journal["records"][challenge]
        # The phone_confirmed state is written only after verified:true evidence.
        location = self.lookup(session, record)
        if location is None:
            record["state"] = "unknown"
            self.save(journal)
            return self.answer(record)
        if location.get("phone_verified") != 1:
            record["state"] = "activate_started"
            self.save(journal)
            try:
                status, data = self.transport(session, "PATCH", "settings/company/editpickupcode",
                    {"id": record["location_id"], "phone": record["phone"],
                        "pickup_location_new": record["pickup_location"], "number_verified": True,
                        "name": location.get("name", ""), "email": location.get("email", "")})
                location = self.lookup(session, record) if status == 200 and not rejected(status, data) else None
            except Exception:
                location = None
        record["state"] = "verified" if location and location.get("phone_verified") == 1 else "unknown"
        if record["state"] == "verified":
            journal["active"] = None
        self.save(journal)
        return self.answer(record)

    def verify(self, payload):
        challenge = str(uuid.UUID(payload["challenge_id"]))
        code = payload["code"]
        if not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}", code):
            raise ValueError("Invalid code")
        with self.locked():
            journal = self.load()
            self.expire(journal)
            record = journal["records"].get(challenge)
            if record is None:
                return {"state": "rejected", "verified": False, "retry_after": 0}
            if record["state"] in {"verified", "already_verified"}:
                return self.answer(record)
            if journal.get("active") != challenge or record["state"] not in {"awaiting_code", "code_rejected"}:
                return self.answer(record)
            if record["attempts"] >= 5:
                record["state"] = "attempts_exhausted"
                journal["active"] = None
                self.save(journal)
                return self.answer(record)
            session = self.connected(journal)
            if not session:
                return self.answer(record, "login_required")
            # Recheck target identity before consuming the customer's code.
            if self.lookup(session, record) is None:
                return self.answer(record, "rejected")
            record["attempts"] += 1
            record["state"] = "verify_started"
            self.save(journal)
            try:
                status, data = self.transport(session, "POST", "settings/confirm/otp",
                    {"otp": code, "address_id": "", "module": "1"})
            except Exception:
                record["state"] = "unknown"
                self.save(journal)
                return self.answer(record)
            if confirmed(status, data):
                record["state"] = "phone_confirmed"
                self.save(journal)
                return self.activate(journal, challenge, session)
            if status in (401, 403):
                record["state"] = "awaiting_code"
                self.save(journal)
                return self.answer(record, "login_required")
            record["state"] = "code_rejected" if status < 500 and (rejected(status, data)
                or data.get("verified") is False) else "unknown"
            if record["state"] == "code_rejected" and record["attempts"] >= 5:
                record["state"] = "attempts_exhausted"
                journal["active"] = None
            self.save(journal)
            return self.answer(record, "rejected" if record["state"] == "code_rejected" else None)

    def release(self, payload):
        challenge = str(uuid.UUID(payload["challenge_id"]))
        with self.locked():
            journal = self.load()
            self.expire(journal)
            record = journal["records"].get(challenge)
            if record is None:
                return {"state": "released", "verified": False, "retry_after": 0}
            if record["state"] not in TERMINAL:
                return self.answer(record)
            if journal.get("active") == challenge:
                journal["active"] = None
                self.save(journal)
            return self.answer(record)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, status, result):
        body = json.dumps(result).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def authorized(self):
        value = self.headers.get("Authorization", "")
        return value.startswith("Bearer ") and hmac.compare_digest(
            hashlib.sha256(value[7:].encode()).digest(), self.server.token_hash)

    def do_GET(self):
        if not self.authorized():
            return self.respond(401, {"state": "unauthorized"})
        if self.path != "/status":
            return self.respond(404, {"state": "not_found"})
        try:
            self.respond(200, self.server.broker.status())
        except Exception:
            self.respond(503, {"state": "unavailable", "verified": False})

    def do_POST(self):
        if not self.authorized():
            return self.respond(401, {"state": "unauthorized"})
        routes = {"/otp/request": self.server.broker.request,
            "/otp/verify": self.server.broker.verify, "/otp/release": self.server.broker.release,
            "/otp/resend": self.server.broker.resend}
        if self.path not in routes:
            return self.respond(404, {"state": "not_found"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 4096:
                return self.respond(400, {"state": "invalid_request"})
            self.respond(200, routes[self.path](json.loads(self.rfile.read(size))))
        except (ValueError, KeyError, TypeError):
            self.respond(400, {"state": "invalid_request"})
        except Exception:
            # Never print exceptions: network errors may echo OTP request bodies.
            self.respond(503, {"state": "unavailable", "verified": False})


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--state-dir", type=Path, default=Path("/var/lib/carboncraft-shiprocket"))
    parser.add_argument("--bind", default="172.18.0.1")
    parser.add_argument("--port", type=int, default=8756)
    args = parser.parse_args()
    from renew import renew_session
    broker = Broker(args.state_dir, renew=renew_session)
    server = ThreadingHTTPServer((args.bind, args.port), Handler)
    server.daemon_threads = True
    server.broker = broker
    token = (args.state_dir / "broker-token").read_text().strip()
    if len(token) < 32:
        raise SystemExit("Broker token unavailable")
    server.token_hash = hashlib.sha256(token.encode()).digest()
    server.serve_forever()


if __name__ == "__main__":
    main()
