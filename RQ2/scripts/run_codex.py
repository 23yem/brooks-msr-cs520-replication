"""Run golden requests for one group on Codex CLI and score which skill it loaded.

Usage: run_codex.py GROUP N_TRIALS OUT_CSV [--limit K] [--retry-errors] [--workers W]
  --limit K        only the first K requests of the group (cheap smoke test)
  --retry-errors   rerun only trials marked "error" in an existing OUT_CSV and merge the results
  --workers W      parallel codex runs (default 4)
Env: CODEX_MODEL (default gpt-5.6-terra), CODEX_EFFORT (default medium).

Each cluster's skills are installed in a fresh git repo under .agents/skills/<name>/SKILL.md
(real name + description, stub body). The chosen skill is read from command_execution events
that read a SKILL.md file. If the account hits its usage limit, remaining trials are marked
"error" without being run, so a later --retry-errors resumes where it stopped.
"""
import os, csv, json, re, subprocess, sys, tempfile, shutil, pathlib, threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
MODEL = os.environ.get("CODEX_MODEL", "gpt-5.6-terra")
EFFORT = os.environ.get("CODEX_EFFORT", "medium")
TIMEOUT = 300
BODY = "Stub skill for an evaluation. Reply with the single line 'done' and do nothing else.\n"
SKILL_RE = re.compile(r"skills/([\w.-]+)/SKILL\.md")
LIMIT_RE = re.compile(r"usage limit|rate limit|quota", re.I)

args = sys.argv[1:]
def opt(name, default=None):
    return args[args.index(name) + 1] if name in args else default
group, n, out = args[0], int(args[1]), args[2]
limit, workers = opt("--limit"), int(opt("--workers", 4))

tasks = [t for t in map(json.loads, open(ROOT / "data/golden.jsonl")) if t["group"] == group]
if limit: tasks = tasks[:int(limit)]
skills = {}
for r in csv.DictReader(open(ROOT / "data/selected200.csv")):
    skills.setdefault(r["group"], []).append(r)

def workdir(cluster):
    d = pathlib.Path(tempfile.mkdtemp(prefix=f"codex_{cluster}_"))
    for s in skills[cluster]:
        p = d / ".agents/skills" / s["name"]
        p.mkdir(parents=True)
        desc = s["description"].replace('"', '\\"').replace("\n", " ")
        (p / "SKILL.md").write_text(f'---\nname: {s["name"]}\ndescription: "{desc}"\n---\n\n{BODY}')
    subprocess.run(["git", "init", "-q"], cwd=d, check=True)
    return d

stop = threading.Event()  # set once the usage limit is hit

def run(job):
    t, trial, d = job
    chosen, err, tok_in, tok_out = [], "", 0, 0
    if stop.is_set():
        err = "skipped: usage limit"
    else:
        try:
            pr = subprocess.run(["codex", "exec", "-m", MODEL, "-c", f"model_reasoning_effort={EFFORT}",
                                 "--json", "--ephemeral", "-s", "read-only", "-C", str(d), t["request"]],
                                capture_output=True, text=True, timeout=TIMEOUT, stdin=subprocess.DEVNULL)
            err_ev = ""
            for line in pr.stdout.splitlines():
                try: ev = json.loads(line)
                except ValueError: continue
                it = ev.get("item", {})
                if it.get("type") == "command_execution":
                    chosen += SKILL_RE.findall(it.get("command", ""))
                if ev.get("type") in ("error", "turn.failed"):
                    err_ev = json.dumps(ev)[:200]
                if ev.get("type") == "turn.completed":
                    u = ev.get("usage", {})
                    tok_in, tok_out = u.get("input_tokens", 0), u.get("output_tokens", 0)
            err = err_ev or ("" if pr.returncode == 0 else pr.stderr[-200:])
        except subprocess.TimeoutExpired:
            err = "timeout"
        if err and LIMIT_RE.search(err) and not stop.is_set():
            stop.set()
            print(f"usage limit hit, skipping remaining trials: {err}", file=sys.stderr)
    first = chosen[0] if chosen else ""
    ok = {*t["gold_names"], *t["acceptable_names"]}
    outcome = "error" if err and not chosen else "correct" if first in ok else "wrong" if first else "no_skill"
    return dict(id=t["id"], cluster=t["cluster_id"], tier=t["tier"], trial=trial, request=t["request"],
                gold="|".join(t["gold_names"]), acceptable="|".join(t["acceptable_names"]),
                chosen_first=first, all_loaded="|".join(dict.fromkeys(chosen)), outcome=outcome,
                error=err, model=MODEL, effort=EFFORT, input_tokens=tok_in, output_tokens=tok_out)

jobs = [(t, i + 1) for t in tasks for i in range(n)]
prev = {}
if "--retry-errors" in args:
    prev = {(r["id"], int(r["trial"])): r for r in csv.DictReader(open(out))}
    jobs = [j for j in jobs if prev[(j[0]["id"], j[1])]["outcome"] == "error"]
    print(f"retrying {len(jobs)} errored trials")
if not jobs: sys.exit("nothing to run")
dirs = {c: workdir(c) for c in {t["cluster_id"] for t, _ in jobs}}
print(f"group {group}: {len(jobs)} trials on {MODEL} ({EFFORT}), {workers} workers")
try:
    with ThreadPoolExecutor(workers) as ex:
        new = list(ex.map(run, [(t, i, dirs[t["cluster_id"]]) for t, i in jobs]))
finally:
    for d in dirs.values(): shutil.rmtree(d, ignore_errors=True)
for r in new: prev[(r["id"], r["trial"])] = r
rows = [prev[(t["id"], i + 1)] for t in tasks for i in range(n)]
fields = list(new[0])
with open(out, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore", restval="")
    w.writeheader(); w.writerows(rows)
print(Counter(r["outcome"] for r in rows))
print(f"tokens this run: {sum(r['input_tokens'] for r in new):,} in / {sum(r['output_tokens'] for r in new):,} out")
if stop.is_set(): print(f"stopped early on usage limit; resume with: {' '.join(a for a in sys.argv if a != '--retry-errors')} --retry-errors")
