import json
import os
import subprocess

import pytest

from rq3.stages import s5_score
from rq3.stages.s5_score import CLIError, UsageLimitError, call_model, run

GOOD = '{"score": 2, "evidence": ["q"], "rationale": "r"}'


class FakeProc:
    def __init__(self, stdout="", stderr="", rc=0):
        self.stdout, self.stderr, self.returncode = stdout, stderr, rc


@pytest.fixture
def which(monkeypatch):
    monkeypatch.setattr(s5_score.shutil, "which", lambda c: f"/bin/{c}")
    monkeypatch.setattr(s5_score, "cli_version", lambda c: f"{c} 1.0")


def test_call_claude_parses_result_and_usage(which, monkeypatch):
    seen = {}

    def fake(cmd, input, cwd, env, **kw):
        seen.update(cmd=cmd, input=input, cwd=cwd, env=env)
        usage = {"claude-x": {"outputTokens": 5}}
        return FakeProc(json.dumps({"result": GOOD, "modelUsage": usage}))
    monkeypatch.setattr(subprocess, "run", fake)
    r = call_model("claude", "claude-x", "PROMPT", effort="low")
    assert r["text"] == GOOD and r["reported_model"] == "claude-x"
    assert r["usage"]["claude-x"]["outputTokens"] == 5 and r["cli_version"] == "claude 1.0"
    assert seen["input"] == "PROMPT" and "--effort" in seen["cmd"]
    c = seen["cmd"]  # D21 lean flags
    assert "--strict-mcp-config" in c and "--disable-slash-commands" in c
    assert c[c.index("--setting-sources") + 1] == "" and "--bare" not in c
    assert "answer only in the requested JSON format" in c[c.index("--system-prompt") + 1]
    assert "FinalProject" not in seen["cwd"]  # fresh temp dir, not the repo
    assert seen["env"]["DISABLE_PROMPT_CACHING"] == "1"  # D19
    assert seen["env"]["PATH"] == os.environ["PATH"]  # rest of the env (CLAUDE_CONFIG_DIR) kept


def test_call_codex_reads_output_file(which, monkeypatch):
    def fake(cmd, input, cwd, **kw):
        open(cmd[cmd.index("-o") + 1], "w").write(GOOD)
        return FakeProc("", "model: gpt-6-sol\ntokens used\n1,234\n")
    monkeypatch.setattr(subprocess, "run", fake)
    r = call_model("codex", "gpt-6-sol", "P")
    assert r["text"] == GOOD and r["usage"] == {"tokens_used": 1234}
    assert r["reported_model"] == "gpt-6-sol"


def test_call_codex_tolerates_tokens_line_without_digits(which, monkeypatch):
    def fake(cmd, input, cwd, env, **kw):
        assert env is None  # only the claude call overrides the env
        open(cmd[cmd.index("-o") + 1], "w").write(GOOD)
        return FakeProc("", "tokens used\n,\n")
    monkeypatch.setattr(subprocess, "run", fake)
    assert call_model("codex", "gpt-6-luna", "P")["usage"] == {}


def test_call_vibe_reads_last_assistant_entry(which, monkeypatch):
    def fake(cmd, input, cwd, **kw):
        exp = cmd[cmd.index("--output-dir") + 1]
        os.makedirs(exp)
        open(f"{exp}/export.json", "w").write(
            json.dumps({"usage": {"total_tokens": 9}, "cost_usd": 0.0}))
        entries = [{"role": "user", "content": [{"type": "text", "text": "P"}]},
                   {"type": "reasoning", "text": "hmm"},
                   {"role": "assistant", "content": [{"type": "text", "text": GOOD}]}]
        return FakeProc(json.dumps(entries))
    monkeypatch.setattr(subprocess, "run", fake)
    r = call_model("vibe", "mistral-x", "P")
    assert r["text"] == GOOD and r["usage"] == {"total_tokens": 9, "cost_usd": 0.0}


def test_usage_limit_and_missing_cli(which, monkeypatch):
    limited = FakeProc("", "You hit your usage limit", 1)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: limited)
    with pytest.raises(UsageLimitError):
        call_model("codex", "m", "P", limit_patterns=["usage limit"])
    with pytest.raises(CLIError, match="gemini"):
        call_model("gemini", "m", "P")


def _setup(cfg, con, n_pr=2):
    cfg.raw["scoring"].update(throttle_delay_s=0, usage_limit_backoff_s=[0])
    cfg.raw["scoring"]["models"] = [
        {"name": "claude", "cli": "claude", "model": "c", "effort": "low"},
        {"name": "gpt", "cli": "codex", "model": "g"},
        {"name": "gemini", "cli": "gemini", "model": "x"}]
    con.execute("create or replace table spec_text(repo_name varchar, pr_number int, "
                "text varchar, n_chars int, files varchar[], version_rules varchar[], "
                "missing varchar[], truncated boolean)")
    for i in range(n_pr):
        con.execute("insert into spec_text values ('a/x', ?, ?, 9, [], [], [], false)",
                    [i, f"spec {i}"])


def _fake_call(replies, calls):
    def fake(cli, model, prompt, **kw):
        calls.append((cli, model))
        text = replies[cli].pop(0) if isinstance(replies[cli], list) else replies[cli]
        return {"text": text, "cli_version": f"{cli} 1", "reported_model": model,
                "usage": {"n": 1}}
    return fake


def test_run_tables_cache_and_missing_cli(cfg, con, monkeypatch):
    _setup(cfg, con)
    # gemini missing from PATH
    monkeypatch.setattr(s5_score.shutil, "which", lambda c: None if c == "gemini" else "/x")
    calls: list = []
    monkeypatch.setattr(s5_score, "call_model",
                        _fake_call({"claude": GOOD, "codex": '{"score": 3}'}, calls))
    run(cfg, con)
    assert len(calls) == 4
    cols = [c[0] for c in con.execute("describe spec_score_raw").fetchall()]
    assert {"model_name", "cli", "cli_version", "score", "evidence", "rationale",
            "truncated", "error", "usage"} <= set(cols)
    assert con.execute("select count(*) from spec_score_raw").fetchone()[0] == 4
    s = con.execute("select score, rule, mean, spread, unanimous, n_models from spec_score "
                    "order by pr_number").fetchall()
    assert s[0] == (2, "median", 2.5, 1, False, 2)
    run(cfg, con)                       # idempotent, fully cached
    assert len(calls) == 4
    assert con.execute("select count(*) from spec_score_raw").fetchone()[0] == 4


def test_parse_failure_retries_once_then_null(cfg, con, monkeypatch):
    _setup(cfg, con, n_pr=1)
    cfg.raw["scoring"]["models"] = cfg["scoring"]["models"][:1]
    monkeypatch.setattr(s5_score.shutil, "which", lambda c: "/x")
    calls: list = []
    f = _fake_call({"claude": ["garbage", "still garbage"]}, calls)
    monkeypatch.setattr(s5_score, "call_model", f)
    run(cfg, con)
    assert len(calls) == 2
    sc, err = con.execute("select score, error from spec_score_raw").fetchone()
    assert sc is None and "parse failure" in err
    assert con.execute("select n_models, score from spec_score").fetchone() == (0, None)

    calls.clear()                       # retry succeeds on the second attempt
    f2 = _fake_call({"claude": ["garbage", GOOD]}, calls)
    monkeypatch.setattr(s5_score, "call_model", f2)
    run(cfg, con)
    assert len(calls) == 2
    assert con.execute("select score, error from spec_score_raw").fetchone() == (2, None)
