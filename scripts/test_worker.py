#!/usr/bin/env python3
"""Runs inside the throwaway test container (started by scripts/test.sh). Not for direct use.

Reads this worker's share of /out/plan.json and runs pytest for each (database, files) group, writing junit xml
to /out. The database name and password are put into DATABASE_URL here so they never appear on a command line.
"""
import argparse
import json
import os
import subprocess
import sys


PREPARE = """
import asyncio, importlib, pkgutil
import app.models
for m in pkgutil.iter_modules(app.models.__path__):
    importlib.import_module('app.models.' + m.name)
from sqlalchemy import text
from app.core.database import Base, engine
async def go():
    async with engine.begin() as c:
        await c.execute(text('CREATE EXTENSION IF NOT EXISTS vector'))
        await c.run_sync(Base.metadata.create_all)
    await engine.dispose()
asyncio.run(go())
"""


TIMEOUT = int(os.environ.get("CC_TEST_TIMEOUT", "2400"))     # one pytest process; a hung test must not hold the VPS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--worker", type=int, required=True)
    ap.add_argument("--isolation", choices=["group", "file"], default="group")
    ap.add_argument("extra", nargs="*")
    a = ap.parse_args()
    plan = next(w for w in json.load(open(a.plan)) if w["worker"] == a.worker)
    pw = os.environ.get("POSTGRES_PASSWORD", "")
    n = 0
    for gi, group in enumerate(plan["groups"]):
        env = dict(os.environ)
        env["CC_TEST_DB_DISPOSABLE"] = "1"      # conftest empties the tables at the start of each test file
        env["DATABASE_URL"] = "postgresql+asyncpg://carboncraft:%s@carboncraft_postgres:5432/%s" % (pw, group["db"])
        if group["profile"].startswith("qualification_test_"):
            env["QUALIFICATION_TEST_DB"] = "1"      # opt-in flag of the qualification analytics suite (it also checks the DB name)
        if group["profile"] != "dtdc_test":     # dtdc rebuilds its own schema; every other suite assumes the tables exist
            subprocess.run([sys.executable, "-c", PREPARE], env=env, stdout=sys.stdout, stderr=subprocess.STDOUT)
        batches = [[f] for f in group["files"]] if a.isolation == "file" else [group["files"]]
        for files in batches:
            n += 1
            cmd = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", "--tb=short", "-W", "ignore",
                   "-o", "junit_family=xunit2", "--junitxml=/out/w%d_%03d.xml" % (a.worker, n),
                   "--continue-on-collection-errors", *a.extra, *files]
            print("[w%d] %s: %d file(s) -> %s" % (a.worker, group["profile"], len(files), group["db"]), flush=True)
            try:
                subprocess.run(cmd, env=env, stdout=sys.stdout, stderr=subprocess.STDOUT, timeout=TIMEOUT)
            except subprocess.TimeoutExpired:
                print("[w%d] TIMEOUT after %ds, pytest killed; files in this batch have no results" % (a.worker, TIMEOUT), flush=True)


if __name__ == "__main__":
    main()
