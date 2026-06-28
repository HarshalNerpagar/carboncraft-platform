#!/usr/bin/env python3
"""
CarbonCraft Office Print Bridge
===============================

A tiny, dependency-free program that runs on the office PC (next to the printer)
and prints shipping labels that agents queue from the dashboard — from anywhere.

How it works (outbound-only; nothing on your network is exposed):

    dashboard "Print label" click
        -> backend queues a print job
    THIS bridge polls the backend over HTTPS every few seconds
        -> claims the next job
        -> downloads the label PDF *from the backend* (never from Shiprocket)
        -> prints it silently to the configured printer (via SumatraPDF)
        -> tells the backend "printed" / "failed"

Requirements:
  * Python 3.8+  (standard library only — no `pip install` needed)
  * SumatraPDF (free, portable) for reliable silent PDF printing — put
    SumatraPDF.exe next to this script, or set `sumatra_path` in config.ini.
  * config.ini  (copy config.example.ini -> config.ini and fill it in)

Run:
    python print_bridge.py config.ini

Security:
  * Talks ONLY to the CarbonCraft backend over HTTPS (TLS verified).
  * Authenticates with a shared token (x-api-key) from config.ini.
  * Downloaded label PDFs are deleted immediately after each print.
"""

import configparser
import json
import logging
import os
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from logging.handlers import RotatingFileHandler
from urllib.parse import quote

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ACTIVE_BACKOFF_CAP = 60  # seconds

STOP = False


def _handle_stop(*_a):
    global STOP
    STOP = True


# ----------------------------------------------------------------- config

def load_config(path):
    if not os.path.isfile(path):
        sys.exit(f"Config file not found: {path}\nCopy config.example.ini -> config.ini and fill it in.")
    cfg = configparser.ConfigParser()
    cfg.read(path, encoding="utf-8")
    if "bridge" not in cfg:
        sys.exit("config.ini is missing the [bridge] section.")
    b = cfg["bridge"]
    conf = {
        "base_url": (b.get("base_url", fallback="") or "").strip().rstrip("/"),
        "token": (b.get("token", fallback="") or "").strip(),
        "printer_name": (b.get("printer_name", fallback="") or "").strip(),
        "poll_seconds": b.getint("poll_seconds", fallback=3),
        "print_settings": (b.get("print_settings", fallback="fit") or "").strip(),
        "sumatra_path": (b.get("sumatra_path", fallback="") or "").strip(),
        "log_dir": (b.get("log_dir", fallback=os.path.join(SCRIPT_DIR, "logs")) or "").strip(),
        "http_timeout": b.getint("http_timeout", fallback=60),
    }
    if not conf["base_url"]:
        sys.exit("config.ini: 'base_url' is required (e.g. https://api-dashboard.carboncraft.in)")
    if not conf["token"]:
        sys.exit("config.ini: 'token' is required (PRINT_BRIDGE_TOKEN from the server .env)")
    return conf


def setup_logging(log_dir):
    try:
        os.makedirs(log_dir, exist_ok=True)
        file_handler = RotatingFileHandler(
            os.path.join(log_dir, "print-bridge.log"),
            maxBytes=2 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        handlers = [file_handler, logging.StreamHandler(sys.stdout)]
    except Exception:
        handlers = [logging.StreamHandler(sys.stdout)]
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=handlers,
    )
    return logging.getLogger("print-bridge")


# ----------------------------------------------------------------- http

class Bridge:
    def __init__(self, conf, log):
        self.conf = conf
        self.log = log
        self.ctx = ssl.create_default_context()  # TLS verification ON
        self.bridge_id = socket.gethostname()[:64]
        self._headers = {
            "x-api-key": conf["token"],
            "User-Agent": "cc-print-bridge/1.0",
        }

    def _request(self, method, path, data=None, raw=False):
        url = self.conf["base_url"] + path
        body = json.dumps(data).encode("utf-8") if data is not None else None
        req = urllib.request.Request(url, data=body, method=method)
        for k, v in self._headers.items():
            req.add_header(k, v)
        if body is not None:
            req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(req, timeout=self.conf["http_timeout"], context=self.ctx) as resp:
            content = resp.read()
        if raw:
            return content
        return json.loads(content or b"{}")

    # ---- bridge protocol ----

    def poll(self):
        """Return the next claimed job dict, or None when the queue is empty."""
        path = f"/api/v1/bridge/poll?bridge_id={quote(self.bridge_id)}"
        data = self._request("GET", path)
        return data.get("job")

    def download_label(self, job_id):
        """Download the label PDF to a temp file; return its path."""
        content = self._request("GET", f"/api/v1/bridge/jobs/{job_id}/label.pdf", raw=True)
        if not content[:4] == b"%PDF":
            raise ValueError("downloaded file is not a PDF")
        fd, path = tempfile.mkstemp(suffix=".pdf", prefix="cclabel_")
        with os.fdopen(fd, "wb") as f:
            f.write(content)
        return path

    def ack(self, job_id, status, error=None):
        payload = {"status": status, "printer_name": self.conf["printer_name"] or None}
        if error:
            payload["error"] = str(error)[:500]
        try:
            self._request("POST", f"/api/v1/bridge/jobs/{job_id}/ack", payload)
        except Exception as e:  # ack is best-effort; stuck jobs are reclaimed server-side
            self.log.warning("ack(%s) failed: %s", status, e)

    # ---- printing ----

    def resolve_sumatra(self):
        if self.conf["sumatra_path"] and os.path.isfile(self.conf["sumatra_path"]):
            return self.conf["sumatra_path"]
        local = os.path.join(SCRIPT_DIR, "SumatraPDF.exe")
        if os.path.isfile(local):
            return local
        return None

    def print_pdf(self, pdf_path):
        """Print a PDF silently. Returns (ok: bool, error: str|None)."""
        sumatra = self.resolve_sumatra()
        if not sumatra:
            return False, (
                "SumatraPDF.exe not found — place it next to print_bridge.py or set "
                "'sumatra_path' in config.ini (see README)"
            )
        args = [sumatra]
        if self.conf["printer_name"]:
            args += ["-print-to", self.conf["printer_name"]]
        else:
            args += ["-print-to-default"]
        args += ["-silent"]
        if self.conf["print_settings"]:
            args += ["-print-settings", self.conf["print_settings"]]
        args += [pdf_path]
        try:
            r = subprocess.run(args, capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            return False, "printing timed out (printer not responding?)"
        except Exception as e:
            return False, f"could not launch printer: {e}"
        if r.returncode == 0:
            return True, None
        detail = (r.stderr or r.stdout or "").strip()[:300]
        return False, f"SumatraPDF exit {r.returncode}: {detail}" if detail else f"SumatraPDF exit {r.returncode}"


# ----------------------------------------------------------------- main loop

def run(bridge, log):
    poll_seconds = bridge.conf["poll_seconds"]
    backoff = poll_seconds
    printer = bridge.conf["printer_name"] or "(default printer)"
    log.info("Print bridge started — host=%s printer=%s server=%s",
             bridge.bridge_id, printer, bridge.conf["base_url"])

    while not STOP:
        pdf_path = None
        try:
            job = bridge.poll()
            if not job:
                time.sleep(poll_seconds)
                backoff = poll_seconds
                continue

            job_id = job["id"]
            log.info("Claimed job %s (shipment %s)", job_id, job.get("shipment_id"))
            bridge.ack(job_id, "printing")

            try:
                pdf_path = bridge.download_label(job_id)
            except urllib.error.HTTPError as e:
                msg = f"could not fetch label (HTTP {e.code})"
                log.error("%s for job %s", msg, job_id)
                bridge.ack(job_id, "failed", msg)
                continue

            ok, err = bridge.print_pdf(pdf_path)
            if ok:
                log.info("Printed job %s", job_id)
                bridge.ack(job_id, "printed")
            else:
                log.error("Print failed for job %s: %s", job_id, err)
                bridge.ack(job_id, "failed", err)

            backoff = poll_seconds  # drain the queue without sleeping

        except urllib.error.HTTPError as e:
            if e.code == 401:
                log.error("Unauthorized (401) — the token in config.ini does not match the server. "
                          "Fix it and restart. Backing off %ss.", backoff)
            else:
                log.warning("Server returned HTTP %s — backing off %ss", e.code, backoff)
            time.sleep(backoff)
            backoff = min(backoff * 2, ACTIVE_BACKOFF_CAP)
        except (urllib.error.URLError, OSError) as e:
            log.warning("Network/IO issue: %s — backing off %ss (is the PC online?)", e, backoff)
            time.sleep(backoff)
            backoff = min(backoff * 2, ACTIVE_BACKOFF_CAP)
        except Exception:
            log.exception("Unexpected error")
            time.sleep(poll_seconds)
        finally:
            if pdf_path:
                try:
                    os.remove(pdf_path)  # never leave customer PII on disk
                except OSError:
                    pass

    log.info("Print bridge stopped.")


def main():
    config_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(SCRIPT_DIR, "config.ini")
    conf = load_config(config_path)
    log = setup_logging(conf["log_dir"])

    for sig in (signal.SIGINT, getattr(signal, "SIGTERM", None)):
        if sig is not None:
            try:
                signal.signal(sig, _handle_stop)
            except (ValueError, OSError):
                pass

    bridge = Bridge(conf, log)
    if not bridge.resolve_sumatra():
        log.warning("SumatraPDF.exe not found yet — printing will fail until it's installed (see README).")
    run(bridge, log)


if __name__ == "__main__":
    main()
