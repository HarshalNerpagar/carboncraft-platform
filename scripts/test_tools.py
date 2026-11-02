#!/usr/bin/env python3
"""Helpers for scripts/test.sh (host side, stdlib only, python >= 3.8).

  select  -- decide which backend test files relate to the current change
  plan    -- split files into <= N balanced worker shards, grouped by DB profile
  report  -- read junit xml from the workers, compare with KNOWN_FAILURES.txt

Nothing here touches production; it only reads git, source files and test output.
"""
import argparse
import ast
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

TEST_ROOT_FILES = ("backend/tests/conftest.py", "backend/requirements.txt", "backend/constraints.txt",
                   "backend/Dockerfile")
# Prompt / business-data changes: the brain reads these at runtime through paths the import graph cannot see.
PROMPT_DATA = re.compile(r"^backend/app/(services/customer_pilot_[a-z_]+\.(json|md|txt)|prompts/|knowledge/|assets/templates/)")
PROMPT_TESTS = re.compile(r"test_customer_pilot_(prompt|prompt_budget|owner_brain|flow|lessons|founder_rulings|policy)\.py$")
# Imports that fan out to the whole app and carry no real dependency for a test: do not walk back through them.
BARRIERS = {"app.main", "app.api"}
DB_SUFFIX = re.compile(r"""endswith\(\s*['"]([^'"]+)['"]\s*\)""")
DEFAULT_PROFILE = "customer_pilot_test"
HUB = 10


def git(root, *args, check=False):
    p = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    if check and p.returncode:
        raise SystemExit(p.stderr)
    return p.stdout.strip() if p.returncode == 0 else ""


# ---------------------------------------------------------------- base / changed files
def release_sha(root):
    common = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    main = Path(common).parent if common else Path(root)
    best = None
    for f in (main / "output" / "releases").glob("*.json"):
        try:
            d = json.loads(f.read_text())
        except Exception:
            continue
        sha = d.get("git_sha") if isinstance(d, dict) else None
        if not sha or not git(root, "cat-file", "-t", sha + "^{commit}"):
            continue
        key = str(d.get("released_at") or "")
        if best is None or key > best[0]:
            best = (key, sha, f.name)
    return best


def pick_base(root, explicit):
    if explicit:
        return git(root, "merge-base", explicit, "HEAD") or explicit, "explicit base %s" % explicit
    rel = release_sha(root)
    if rel:
        mb = git(root, "merge-base", rel[1], "HEAD")
        if mb:
            return mb, "merge-base with live release %s (%s)" % (rel[1][:7], rel[2])
    base = git(root, "rev-parse", "HEAD~1")
    return (base or git(root, "hash-object", "-t", "tree", "/dev/null")), "HEAD~1 (no usable release manifest)"


def changed_files(root, base):
    out = set(git(root, "diff", "--name-only", base).splitlines())
    out |= set(git(root, "ls-files", "-o", "--exclude-standard").splitlines())
    return sorted(f for f in out if f and not f.startswith("output/"))


# ---------------------------------------------------------------- module graph
class Graph:
    def __init__(self, root):
        self.root = Path(root)
        self.mods = {}        # module name -> relative path
        self.paths = {}       # relative path -> primary module name
        self.edges = {}       # module -> set(module)
        self.text = {}        # relative path -> source text
        self._scan()

    def _add(self, name, rel):
        self.mods.setdefault(name, rel)
        self.paths.setdefault(rel, name)

    def _scan(self):
        r = self.root
        for p in sorted((r / "backend" / "app").rglob("*.py")):
            rel = p.relative_to(r).as_posix()
            parts = list(p.relative_to(r / "backend").with_suffix("").parts)
            if parts[-1] == "__init__":
                parts = parts[:-1]
            self._add(".".join(parts), rel)
        for p in sorted((r / "backend" / "tests").rglob("*.py")):
            rel = p.relative_to(r).as_posix()
            if p.name == "conftest.py":
                continue
            stem = p.stem
            self._add(stem, rel)
            self.mods.setdefault("tests." + stem, rel)
            if "/" in p.relative_to(r / "backend" / "tests").as_posix():
                self.mods.setdefault("tests." + p.relative_to(r / "backend" / "tests").with_suffix("").as_posix().replace("/", "."), rel)
        for d in ("scripts", "backend/scripts", "customer-pilot"):
            for p in sorted((r / d).glob("*.py")) if (r / d).is_dir() else []:
                self._add(p.stem, p.relative_to(r).as_posix())
        for rel in set(self.mods.values()):
            self.text[rel] = (r / rel).read_text(errors="replace")
        # Re-exports in package __init__ files: name -> origin module
        self.reexport = {}
        for name, rel in list(self.mods.items()):
            if rel.endswith("/__init__.py"):
                self.reexport[name] = self._bindings(name, rel)
        for name, rel in self.mods.items():
            self.edges[name] = self._imports(name, rel)

    def _resolve(self, dotted):
        parts = dotted.split(".")
        while parts:
            cand = ".".join(parts)
            if cand in self.mods:
                return cand
            parts.pop()
        return None

    def _abs(self, mod, rel, level, module):
        if not level:
            return module or ""
        pkg = mod.split(".") if rel.endswith("/__init__.py") else mod.split(".")[:-1]
        pkg = pkg[: len(pkg) - (level - 1)] if level > 1 else pkg
        return ".".join(pkg + ([module] if module else []))

    def _bindings(self, mod, rel):
        out = {}
        try:
            tree = ast.parse(self.text[rel])
        except SyntaxError:
            return out
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom):
                base = self._abs(mod, rel, n.level, n.module)
                for a in n.names:
                    sub = base + "." + a.name
                    out[a.asname or a.name] = sub if sub in self.mods else base
        return out

    def _origin(self, pkg, name, seen=()):
        if pkg in seen:
            return pkg
        target = self.reexport.get(pkg, {}).get(name)
        if target and target != pkg:
            if target in self.reexport and name in self.reexport[target]:
                return self._origin(target, name, seen + (pkg,))
            return target
        return pkg

    def _imports(self, mod, rel):
        deps = set()
        try:
            tree = ast.parse(self.text[rel])
        except SyntaxError:
            return deps
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                for a in n.names:
                    t = self._resolve(a.name)
                    if t:
                        deps.add(t)
            elif isinstance(n, ast.ImportFrom):
                base = self._abs(mod, rel, n.level, n.module)
                for a in n.names:
                    sub = base + "." + a.name
                    if sub in self.mods:
                        deps.add(sub)
                    elif base in self.mods:
                        deps.add(self._origin(base, a.name))
                    else:
                        t = self._resolve(base)
                        if t:
                            deps.add(t)
            elif isinstance(n, ast.Constant) and isinstance(n.value, str):
                for m in re.finditer(r"\bapp(?:\.\w+)+", n.value):    # importlib / monkeypatch targets
                    t = self._resolve(m.group(0))
                    if t:
                        deps.add(t)
        deps.discard(mod)
        return deps

    def dependents(self, seeds, test_seeds=()):
        """Who (transitively) imports a seed. Returns {module: module it was reached from}.

        App modules are walked through, except hubs (imported by more than HUB modules, e.g. the pilot service
        that half the code base imports): those are reached but not expanded, otherwise every change selects
        every test. Test modules are only walked through for changed test helpers (test_seeds)."""
        rev = {}
        for m, ds in self.edges.items():
            if m in BARRIERS:
                continue            # app.main / app.api import the whole app; that is not a real dependency
            for d in ds:
                rev.setdefault(d, set()).add(m)
        is_test = lambda m: self.mods[m].startswith("backend/tests/")
        why, queue = {s: None for s in list(seeds) + list(test_seeds)}, list(seeds)
        while queue:
            cur = queue.pop(0)
            if cur not in seeds and len([p for p in rev.get(cur, ()) if not is_test(p)] + [p for p in rev.get(cur, ()) if is_test(p)]) > HUB:
                continue            # hub: selected, not expanded
            for p in sorted(rev.get(cur, ())):
                if p not in why:
                    why[p] = cur
                    if not is_test(p):
                        queue.append(p)
        queue = list(test_seeds)
        while queue:                # changed test helper -> tests that import it (fixtures)
            cur = queue.pop(0)
            for p in sorted(rev.get(cur, ())):
                if is_test(p) and p not in why:
                    why[p] = cur
                    queue.append(p)
        for m in BARRIERS:          # tests that import app.main directly depend on the router modules only through it
            if m in seeds:
                for p, ds in self.edges.items():
                    if m in ds and p not in why:
                        why[p] = m
        return why


def chain(why, mod):
    out = [mod]
    while why.get(out[-1]):
        out.append(why[out[-1]])
    return " <- ".join(out)


def all_test_files(root):
    base = Path(root) / "backend" / "tests"
    return sorted(p.relative_to(Path(root) / "backend").as_posix() for p in base.rglob("test_*.py"))


def select(root, base_arg):
    base, base_note = pick_base(root, base_arg)
    changed = changed_files(root, base)
    notes = ["base: %s -> %s" % (base_note, base[:9]), "changed files: %d" % len(changed)]
    g = Graph(root)
    tests = all_test_files(root)
    chosen = {}

    def pick(t, reason):
        chosen.setdefault(t, []).append(reason)

    seeds, test_seeds, ignored = set(), set(), []
    for f in changed:
        if f in TEST_ROOT_FILES:
            return {"files": tests, "reasons": {t: ["%s changed: test infrastructure, running everything" % f] for t in tests},
                    "notes": notes, "all": True}
        if f.startswith("backend/tests/") and f.endswith(".py") and Path(root, f).exists():
            t = f[len("backend/"):]
            if Path(t).name.startswith("test_"):
                pick(t, "test itself changed")
        prompt_change = bool(PROMPT_DATA.match(f) or (f.endswith(("_prompt.py", "_brain.py")) and "customer_pilot" in f))
        if prompt_change:
            for t in tests:
                if PROMPT_TESTS.search(t):
                    pick(t, "prompt/business change (%s)" % Path(f).name)
        mod = g.paths.get(f)
        if mod and f.startswith("backend/tests/"):
            test_seeds.add(mod)
        elif mod:
            seeds.add(mod)
            if f.endswith("/__init__.py"):      # a package init runs for every module under it
                seeds |= {m for m in g.mods if m.startswith(mod + ".")}
        elif f.startswith("backend/") and not f.startswith("backend/tests/"):
            name = Path(f).name                 # data file: any module or test that mentions its name depends on it
            prompt = bool(PROMPT_DATA.match(f))  # prompt/business data: the named prompt tests, plus tests that name the file
            hit = [m for m, rel in g.mods.items() if name in g.text.get(rel, "")
                   and not (prompt and not rel.startswith("backend/tests/"))]
            if hit:
                seeds |= set(hit)
            elif not prompt_change:
                ignored.append(f)
        elif f.startswith("backend/tests/") and not f.endswith(".py"):
            name = Path(f).name
            seeds |= {m for m, rel in g.mods.items() if name in g.text.get(rel, "")}
        else:
            ignored.append(f)
    why = g.dependents(seeds, test_seeds) if (seeds or test_seeds) else {}
    for m, rel in g.mods.items():
        if m in why and rel.startswith("backend/tests/") and Path(rel).name.startswith("test_"):
            t = rel[len("backend/"):]
            src = chain(why, m)
            pick(t, "imports changed module: " + src if why.get(m) else "changed module itself")
    if ignored:
        notes.append("not covered by backend tests (ignored): " + ", ".join(ignored[:8]) + (" ..." if len(ignored) > 8 else ""))
    files = sorted(chosen)
    return {"files": files, "reasons": chosen, "notes": notes, "all": False}


# ---------------------------------------------------------------- planning
def profile_of(g, rel):
    """DB-name suffix a test file insists on (directly or via the test modules it imports)."""
    seen, todo = set(), [g.paths.get("backend/" + rel)]
    while todo:
        m = todo.pop()
        if not m or m in seen:
            continue
        seen.add(m)
        r = g.mods[m]
        if r.startswith("backend/tests/"):
            for hit in DB_SUFFIX.findall(g.text[r]):
                if "test" in hit:
                    return hit.lstrip("/").lstrip("_")
            todo.extend(d for d in g.edges.get(m, ()) if g.mods[d].startswith("backend/tests/"))
    return DEFAULT_PROFILE


def estimate(rel, root, durations):
    if rel in durations:
        return durations[rel]
    try:
        size = (Path(root) / "backend" / rel).stat().st_size
    except OSError:
        size = 20000
    return 2 + size / 4000.0          # no history yet: guess from file size


def plan(root, files, workers, durations_path, run_id):
    g = Graph(root)
    try:
        durations = json.loads(Path(durations_path).read_text())
    except Exception:
        durations = {}
    items = sorted(((estimate(f, root, durations), f) for f in files), reverse=True)
    n = max(1, min(workers, len(items)))
    shards = [{"load": 0.0, "files": []} for _ in range(n)]
    for cost, f in items:                         # longest-processing-time-first
        s = min(shards, key=lambda x: x["load"])
        s["files"].append(f)
        s["load"] += cost
    out = []
    for i, s in enumerate(shards, 1):
        groups = {}
        for f in sorted(s["files"]):
            groups.setdefault(profile_of(g, f), []).append(f)
        out.append({"worker": i, "est_seconds": round(s["load"]),
                    "groups": [{"profile": p, "db": "%s_w%d_%s" % (run_id, i, p), "files": fs} for p, fs in sorted(groups.items())]})
    return out


# ---------------------------------------------------------------- report
def load_known(path):
    known = {}
    if Path(path).exists():
        for line in Path(path).read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            node, _, why = line.partition("#")
            known[node.strip()] = why.strip()
    return known


def junit_results(out_dir):
    """-> (outcomes {nodeid: (status, detail)}, per_file {file: [passed, failed, skipped, secs]})"""
    outcomes, per_file = {}, {}
    for x in sorted(Path(out_dir).glob("*.xml")):
        try:
            root = ET.parse(x).getroot()
        except ET.ParseError:
            continue
        for tc in root.iter("testcase"):
            cls, name = tc.get("classname", ""), tc.get("name", "")
            collection = not cls
            segs = (name if collection else cls).split(".")
            idx = next((i for i, p in enumerate(segs) if p.startswith("test_")), len(segs) - 1)
            node_file = "/".join(segs[: idx + 1]) + ".py"
            klass = [] if collection else segs[idx + 1:]
            node = node_file + "::" + ("<collection>" if collection else "::".join(klass + [name]))
            status, detail = "passed", ""
            for child in tc:
                if child.tag in ("failure", "error"):
                    status = "failed"
                    detail = scrub(child.get("message") or "")[:300] + "\n" + scrub(child.text or "")[-1500:]
                elif child.tag == "skipped":
                    status, detail = "skipped", (child.get("message") or "")[:120]
            outcomes[node] = (status, detail)
            pf = per_file.setdefault(node_file, [0, 0, 0, 0.0])
            pf[{"passed": 0, "failed": 1, "skipped": 2}[status]] += 1
            pf[3] += float(tc.get("time") or 0)
    return outcomes, per_file


def matches(node, known):
    if node in known:
        return node
    for k in known:
        if k.endswith("::*") and node.startswith(k[:-1]):
            return k
        if "::" in node and node.split("::")[0] + "::<collection>" == k:
            return k
    # parametrised ids: tests/x.py::test_a[param] matches tests/x.py::test_a
    base = node.split("[")[0]
    return base if base in known else None


def scrub(text, secrets=None):
    """Remove credentials before anything is shortened or printed (a cut password is still a leaked password)."""
    for sec in (secrets if secrets is not None else [os.environ.get("POSTGRES_PASSWORD", "")]):
        if sec:
            text = text.replace(sec, "***")
    return re.sub(r"(://[^:/@\s]+:)[^@\s]+@", r"\1***@", text)


def report(out_dir, known_path, files, elapsed, run_info, secrets, verbose):
    outcomes, per_file = junit_results(out_dir)
    known = load_known(known_path)
    failed = {n: d for n, (s, d) in outcomes.items() if s == "failed"}
    # worker-level crashes / files that produced no result at all
    seen_files = set(per_file)
    missing = [f for f in files if f not in seen_files and not any(n.startswith(f + "::") for n in outcomes)]
    new = {n: d for n, d in failed.items() if not matches(n, known)}
    still = sorted(n for n in failed if matches(n, known))
    fixed = []
    ran_files = set(files)
    for k in known:
        kfile = k.split("::")[0]
        if kfile not in ran_files:
            continue
        if k.endswith("::*") or k.endswith("::<collection>"):
            if not any(matches(n, {k: ""}) for n in failed):
                fixed.append(k)
        elif k.split("[")[0] not in {n.split("[")[0] for n in failed}:
            # only 'fixed' if the test actually ran and was not failing
            if any(n.split("[")[0] == k for n in outcomes):
                fixed.append(k)
    tot = {"passed": 0, "failed": 0, "skipped": 0}
    for s, _ in outcomes.values():
        tot[s] += 1
    reasons = {}
    for s_, d in outcomes.values():
        if s_ == "skipped":
            key = re.sub(r"^.*?: ?", "", d) if d.startswith("Skipped") else d
            reasons[key or "unspecified"] = reasons.get(key or "unspecified", 0) + 1
    print("")
    print("=" * 72)
    print("files: %d   tests: %d passed, %d failed, %d skipped   time: %.0fs   (%s)"
          % (len(files), tot["passed"], tot["failed"], tot["skipped"], elapsed, run_info))
    if reasons:
        top = sorted(reasons.items(), key=lambda kv: -kv[1])[:3]
        print("skipped by: " + "; ".join("%d x %s" % (n, r[:60]) for r, n in top))
    if per_file:
        bad = [(f, v) for f, v in sorted(per_file.items()) if v[1]]
        for f, v in bad:
            print("  FAIL %-62s %d failed / %d passed / %d skipped" % (f, v[1], v[0], v[2]))
    if missing:
        print("NO RESULTS for %d file(s) (worker crashed or not collected): %s" % (len(missing), ", ".join(missing)))
    if still:
        print("known failures still failing: %d (see backend/tests/KNOWN_FAILURES.txt)" % len(still))
    if fixed:
        print("FIXED (listed in KNOWN_FAILURES.txt but now passing, remove them):")
        for k in fixed:
            print("  + " + k)
    if new:
        print("NEW FAILURES: %d" % len(new))
        for n in sorted(new):
            print("  - " + n)
            if verbose:
                print("      " + scrub(new[n], secrets).replace("\n", "\n      ")[:1800])
    else:
        print("no new failures")
    print("=" * 72)
    # persist durations for the next plan
    return outcomes, per_file, bool(new or missing)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("select"); s.add_argument("--root", required=True); s.add_argument("--base")
    p = sub.add_parser("plan"); p.add_argument("--root", required=True); p.add_argument("--workers", type=int, default=4)
    p.add_argument("--durations", required=True); p.add_argument("--run-id", required=True); p.add_argument("files", nargs="+")
    r = sub.add_parser("report"); r.add_argument("--out", required=True); r.add_argument("--known", required=True)
    r.add_argument("--elapsed", type=float, required=True); r.add_argument("--info", default=""); r.add_argument("--durations")
    r.add_argument("--verbose", action="store_true"); r.add_argument("files", nargs="+")
    a = ap.parse_args()
    if a.cmd == "select":
        print(json.dumps(select(a.root, a.base)))
    elif a.cmd == "plan":
        print(json.dumps(plan(a.root, a.files, a.workers, a.durations, a.run_id)))
    else:
        secrets = [os.environ.get("POSTGRES_PASSWORD", "")]
        outcomes, per_file, bad = report(a.out, a.known, a.files, a.elapsed, a.info, secrets, a.verbose)
        if a.durations and per_file:
            try:
                path = Path(a.durations)
                path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    cur = json.loads(path.read_text())
                except Exception:
                    cur = {}
                for f, v in per_file.items():
                    cur[f] = round(v[3] + 1, 1)
                path.write_text(json.dumps(cur, indent=0, sort_keys=True))
            except OSError:
                pass
        sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
