"""S5: score each PR's spec bundle for HOW-to-build detail (0–3) with three LLMs.

    spec_score_raw  one row per (PR, model): score, evidence quotes, raw response
    spec_score      one row per PR: aggregated score + agreement diagnostics

Input: table spec_text (written by s5_spec_text.py, `make spectext`).
Rubric: annotation/rubric.md. Prompt: prompts/score_how_detail.md.
Env: RQ3_LIMIT=N scores only the first N PRs (smoke runs).
A configured model whose CLI isn't on PATH is skipped loudly (docs/decisions.md D16).
Aggregation (docs/decisions.md D7): majority of the three; if all three differ,
the median. We also keep the mean as a robustness variable.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import statistics
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from rq3.cache import DiskCache
from rq3.config import ROOT, Config
from rq3.db import record_funnel

PROMPT_PATH = ROOT / "prompts" / "score_how_detail.md"
VALID = {0, 1, 2, 3}


def build_prompt(spec_text: str, max_chars: int) -> tuple[str, bool]:
    truncated = len(spec_text) > max_chars
    body = spec_text[:max_chars]
    return PROMPT_PATH.read_text().replace("{{SPEC}}", body), truncated


def parse_response(text: str) -> dict:
    """Models must return JSON {"score": int, "evidence": [str], "rationale": str}.
    Tolerates a fenced block or leading prose; raises ValueError otherwise."""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON object in response")
    obj = json.loads(m.group(0))
    score = int(obj["score"])
    if score not in VALID:
        raise ValueError(f"score {score} outside 0–3")
    return {"score": score, "evidence": list(obj.get("evidence", [])),
            "rationale": str(obj.get("rationale", ""))}


def aggregate(scores: list[int]) -> dict:
    """Majority vote, falling back to the median when every model disagrees."""
    if not scores:
        raise ValueError("no scores")
    counts = {s: scores.count(s) for s in set(scores)}
    top, k = max(counts.items(), key=lambda kv: (kv[1], -kv[0]))
    rule = "majority" if k > len(scores) / 2 else "median"
    value = top if rule == "majority" else int(statistics.median_low(scores))
    return {"score": value, "rule": rule, "mean": sum(scores) / len(scores),
            "spread": max(scores) - min(scores), "unanimous": len(counts) == 1}


class UsageLimitError(RuntimeError):
    """The CLI reported a usage/rate limit (after backing off)."""


class CLIError(RuntimeError):
    """The CLI failed for a reason other than a usage limit."""


SYSTEM_PROMPT = "You are a careful annotator. Return only JSON."
# D21: the lean claude call (see decisions.md); other CLIs keep SYSTEM_PROMPT.
CLAUDE_SYSTEM_PROMPT = ("You are a careful annotator. Follow the user's instructions exactly "
                        "and answer only in the requested JSON format.")


def cli_version(cli: str) -> str:
    out = subprocess.run([cli, "--version"], capture_output=True, text=True, timeout=60)
    return (out.stdout or out.stderr).strip().splitlines()[0]


def _is_limit(text: str, patterns: list[str]) -> bool:
    low = text.lower()
    return any(p.lower() in low for p in patterns)


def call_model(cli: str, model: str, prompt: str, *, effort: str | None = None,
               timeout: int = 900, limit_patterns: list[str] | None = None) -> dict:
    """Run one prompt through a local CLI on subscription usage (no API keys) and
    return {"text", "cli_version", "reported_model", "usage"}. One uncached call.

    Prompt on stdin, cwd = a fresh empty temp dir (so the CLI can't load this repo's
    AGENTS.md/CLAUDE.md). Verified headless invocations (2026-11-07):

      claude: claude -p --model M --output-format json --tools "" --no-session-persistence
                --setting-sources "" --effort E --system-prompt "..."
              -> JSON on stdout; answer in ["result"], usage in ["modelUsage"]
      codex:  codex exec -m M --skip-git-repo-check --sandbox read-only --ephemeral -o TMP -
              -> the answer is the contents of TMP
      vibe:   vibe --prompt-file TMP/prompt.txt --model M --output json --max-turns 1
                --enabled-tools none --system-prompt-file TMP/system.txt --output-dir TMP/exp
              -> JSON list of entries on stdout; answer = last assistant entry's text;
                 usage in TMP/exp/export.json (verified 2026-11-30, vibe 3.1.2)
      gemini: CLI not installed; raises CLIError until its flags are verified.

    Raises UsageLimitError when the output matches `limit_patterns`, CLIError otherwise.
    """
    patterns = limit_patterns or []
    if cli == "gemini" or shutil.which(cli) is None:
        raise CLIError(f"CLI '{cli}' is not installed or not on PATH"
                       + (" (gemini flags are unverified, see #14)" if cli == "gemini" else ""))
    version = cli_version(cli)
    env = None  # inherit, so CLAUDE_CONFIG_DIR picks the Claude account
    with tempfile.TemporaryDirectory(prefix="rq3-llm-") as tmp:
        if cli == "claude":
            cmd = ["claude", "-p", "--model", model, "--output-format", "json", "--tools", "",
                   "--no-session-persistence", "--setting-sources", "",
                   "--system-prompt", CLAUDE_SYSTEM_PROMPT,
                   "--strict-mcp-config", "--disable-slash-commands"]  # D21
            if effort:
                cmd += ["--effort", effort]
            out_file = None
            # D19: every prompt is a different spec, so a prompt-cache write is never
            # read back; it only adds to the input cost charged to the subscription.
            env = {**os.environ, "DISABLE_PROMPT_CACHING": "1"}
        elif cli == "codex":
            out_file = Path(tmp) / "answer.txt"
            cmd = ["codex", "exec", "-m", model, "--skip-git-repo-check", "--sandbox",
                   "read-only", "--ephemeral", "-o", str(out_file), "-"]
        elif cli == "vibe":
            (Path(tmp) / "prompt.txt").write_text(prompt)
            (Path(tmp) / "system.txt").write_text(SYSTEM_PROMPT)
            out_file = None
            cmd = ["vibe", "--prompt-file", str(Path(tmp) / "prompt.txt"), "--model", model,
                   "--output", "json", "--max-turns", "1", "--enabled-tools", "none",
                   "--system-prompt-file", str(Path(tmp) / "system.txt"),
                   "--output-dir", str(Path(tmp) / "exp")]
        else:
            raise CLIError(f"unknown CLI '{cli}'")
        try:
            p = subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                               cwd=tmp, timeout=timeout, env=env)
        except subprocess.TimeoutExpired as e:
            raise CLIError(f"{cli} timed out after {timeout}s") from e
        raw = (p.stdout or "") + "\n" + (p.stderr or "")
        if cli == "claude":
            try:
                obj = json.loads(p.stdout)
            except json.JSONDecodeError:
                obj = None
            if obj is None or obj.get("is_error") or p.returncode != 0:
                msg = (obj or {}).get("result") or raw
                if _is_limit(f"{msg}\n{raw}", patterns):
                    raise UsageLimitError(str(msg)[:300])
                raise CLIError(f"claude failed (rc={p.returncode}): {str(msg)[:300]}")
            usage = obj.get("modelUsage") or {}
            return {"text": obj["result"], "cli_version": version,
                    "reported_model": next(iter(usage), model), "usage": usage}
        if cli == "vibe":
            return _vibe_result(p, raw, version, model, Path(tmp) / "exp", patterns)
        text = out_file.read_text() if out_file.exists() else ""
        if p.returncode != 0 or not text.strip():
            if _is_limit(raw, patterns):
                raise UsageLimitError(raw.strip()[-300:])
            raise CLIError(f"codex failed (rc={p.returncode}): {raw.strip()[-300:]}")
        # A digit first: a lone "," after "tokens used" once crashed a whole run.
        m = re.search(r"tokens used\s*:?\s*(\d[\d,]*)", raw, re.I)
        r = re.search(r"^model:\s*(\S+)", p.stderr or "", re.M)
        return {"text": text, "cli_version": version,
                "reported_model": r.group(1) if r else model,
                "usage": {"tokens_used": int(m.group(1).replace(",", ""))} if m else {}}


def _vibe_result(p, raw: str, version: str, model: str, exp: Path,
                 patterns: list[str]) -> dict:
    try:
        entries = json.loads(p.stdout)
        answer = [e for e in entries if e.get("role") == "assistant"][-1]
        text = "".join(c.get("text", "") for c in answer.get("content") or [])
    except (json.JSONDecodeError, IndexError, AttributeError, TypeError):
        text = ""
    if p.returncode != 0 or not text.strip():
        if _is_limit(raw, patterns):
            raise UsageLimitError(raw.strip()[-300:])
        raise CLIError(f"vibe failed (rc={p.returncode}): {raw.strip()[-300:]}")
    export = exp / "export.json"
    usage = {}
    if export.exists():
        ex = json.loads(export.read_text())
        usage = {**(ex.get("usage") or {}), "cost_usd": ex.get("cost_usd")}
    return {"text": text, "cli_version": version, "reported_model": model, "usage": usage}


class Scorer:
    """Cached, throttled, retrying wrapper around call_model."""

    def __init__(self, cfg: Config, call=None, sleep=time.sleep):
        sc = cfg["scoring"]
        self.cache = DiskCache(cfg.path("cache"), "llm")
        self.delay = float(sc["throttle_delay_s"])
        self.backoff = [float(x) for x in sc["usage_limit_backoff_s"]]
        self.patterns = list(sc["usage_limit_patterns"])
        self.timeout = int(sc["call_timeout_s"])
        self.call, self.sleep = call or call_model, sleep
        self.exhausted: set[str] = set()   # models whose usage limit outlasted the backoff

    def _fresh(self, cli, model, prompt, effort) -> dict:
        """One uncached call with backoff on usage-limit errors, then the throttle."""
        for wait in [*self.backoff, None]:
            try:
                r = self.call(cli, model, prompt, effort=effort, timeout=self.timeout,
                              limit_patterns=self.patterns)
                self.sleep(self.delay)
                return r
            except UsageLimitError:
                if wait is None:
                    raise
                print(f"  usage limit on {cli}/{model}; backing off {wait:.0f}s")
                self.sleep(wait)
        raise AssertionError("unreachable")

    def score(self, cli: str, model: str, prompt: str, effort: str | None = None) -> dict:
        """-> {"parsed": dict|None, "error": str|None, "meta": dict, "cached": bool}.
        Only responses that parse are cached; a parse failure is retried once
        (cache bypassed), then reported as an error (score NULL)."""
        key = {"cli": cli, "model": model, "effort": effort, "prompt": prompt}
        if (hit := self.cache.get(key)) is not None:
            return {"parsed": parse_response(hit["text"]), "error": None, "meta": hit,
                    "cached": True}
        err = None
        for attempt in (1, 2):
            meta = self._fresh(cli, model, prompt, effort)
            try:
                parsed = parse_response(meta["text"])
            except (ValueError, KeyError, TypeError) as e:
                err = f"parse failure (attempt {attempt}): {e}"
                continue
            self.cache.put(key, meta)
            return {"parsed": parsed, "error": None, "meta": meta, "cached": False}
        return {"parsed": None, "error": err, "meta": meta, "cached": False}


def run(cfg: Config, con) -> None:
    sc = cfg["scoring"]
    rows = con.execute("select repo_name, pr_number, text from spec_text "
                       "where text is not null order by 1, 2").fetchall()
    if lim := os.environ.get("RQ3_LIMIT"):
        rows = rows[: int(lim)]
    models = []
    for m in sc["models"]:
        if shutil.which(m["cli"]) is None:    # D16: skip loudly, n_models makes it visible
            print(f"  WARNING: skipping model '{m['name']}': CLI '{m['cli']}' not on PATH "
                  "(spec_score.n_models counts only models that ran)")
            continue
        models.append(m)
    scorer = Scorer(cfg)
    prompts = [build_prompt(text, int(sc["max_spec_chars"])) for _, _, text in rows]

    def one(i: int, m: dict) -> tuple:
        repo, n, _ = rows[i]
        prompt, truncated = prompts[i]
        base = (repo, n, m["name"], m["cli"], m["model"])
        tag = f"  [{i + 1}/{len(rows)}] {repo}#{n} {m['name']}:"
        if m["name"] in scorer.exhausted:
            return (*base, None, None, None, None, None, truncated,
                    "usage limit not cleared; rerun to resume from cache", None, None)
        t0 = time.time()
        try:
            r = scorer.score(m["cli"], m["model"], prompt, m.get("effort"))
        except (UsageLimitError, CLIError) as e:
            if isinstance(e, UsageLimitError):
                scorer.exhausted.add(m["name"])
                print(f"  WARNING: {m['name']} hit its usage limit; rerun to resume")
            print(f"{tag} ERROR {str(e)[-120:]!r}")
            return (*base, None, None, None, None, None, truncated,
                    f"{type(e).__name__}: {e}", None, round(time.time() - t0, 2))
        p, meta = r["parsed"], r["meta"]
        row = (*base, meta["cli_version"], meta["reported_model"],
               p["score"] if p else None, json.dumps(p["evidence"]) if p else None,
               p["rationale"] if p else None, truncated, r["error"],
               json.dumps(meta["usage"]), round(time.time() - t0, 2))
        print(f"{tag} {p['score'] if p else r['error']}"
              f"{' (cached)' if r['cached'] else ''} {row[-1]}s")
        return row

    # D18: every model runs at once, each with its own pool, so a slow or rate-limited
    # model doesn't hold up the others. Rows are re-sorted, so output order is unchanged.
    workers = int(sc.get("workers_per_model", 1))
    pools = [ThreadPoolExecutor(max_workers=workers) for _ in models]
    futs = {(i, j): pools[j].submit(one, i, m)
            for i in range(len(rows)) for j, m in enumerate(models)}
    raw = [futs[k].result() for k in sorted(futs)]
    for pool in pools:
        pool.shutdown()

    con.execute("""create or replace table spec_score_raw(repo_name varchar, pr_number int,
        model_name varchar, cli varchar, model varchar, cli_version varchar,
        reported_model varchar, score int, evidence varchar, rationale varchar,
        truncated boolean, error varchar, usage varchar, seconds double)""")
    con.executemany("insert into spec_score_raw values (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", raw)
    con.execute("""create or replace table spec_score(repo_name varchar, pr_number int,
        score int, rule varchar, mean double, spread int, unanimous boolean,
        n_models int, truncated boolean)""")
    by_pr: dict[tuple, list[int]] = {}
    for r in raw:
        by_pr.setdefault((r[0], r[1]), [])
        if r[7] is not None:
            by_pr[(r[0], r[1])].append(r[7])
    out = []
    for repo, n, text in rows:
        sc_list = by_pr.get((repo, n), [])
        a = aggregate(sc_list) if sc_list else None
        out.append((repo, n, a and a["score"], a and a["rule"], a and a["mean"],
                    a and a["spread"], a and a["unanimous"], len(sc_list),
                    len(text) > int(sc["max_spec_chars"])))
    con.executemany("insert into spec_score values (?,?,?,?,?,?,?,?,?)", out)
    n = "select count(*), count(distinct repo_name) from spec_score"
    for label, prs, repos in record_funnel(con, "s5_score", [
        ("PRs with spec text", n),
        ("+ scored by >=1 model", n + " where n_models >= 1"),
        (f"  of which all {len(models)} configured-and-available models scored",
         n + f" where n_models = {len(models)}"),
    ]):
        print(f"  {prs:>6} PRs  {repos:>4} repos  {label}")
