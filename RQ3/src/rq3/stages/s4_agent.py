"""S4: attribute each PR to the coding agent that wrote it -> table pr_agent.

Evidence sources, strongest first (docs/03-stages.md#s4):
  1. bot author login        e.g. copilot-swe-agent[bot], devin-ai-integration[bot]
  2. commit trailers         Co-Authored-By: Claude <noreply@anthropic.com>
  3. PR-body signature       "Generated with [Claude Code]", "Codex", "cursor.com"
  4. head-branch prefix      claude/, codex/, copilot/, cursor/, devin/
Votes from different sources that name different agents -> `conflict` (excluded).
No evidence -> `unknown` (excluded, reported in the funnel).

`attribute()` is pure so it can be unit-tested on hand-written PRs; `run()` uses
whatever S3 has mined, and falls back to PR metadata only before S3 exists.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from rq3.config import Config
from rq3.db import replace_table

# Order matters only for readability; every matching source casts a vote.
AGENT_PATTERNS: dict[str, dict[str, list[str]]] = {
    "claude": {
        "login": [r"^claude(\[bot\])?$", r"^claude-code"],
        "trailer": [r"co-authored-by:\s*claude\b", r"noreply@anthropic\.com"],
        "body": [r"generated with \[?claude code", r"claude\.(ai|com)/code"],
        "branch": [r"^claude/"],
    },
    "codex": {
        "login": [r"^chatgpt-codex-connector(\[bot\])?$", r"^codex(\[bot\])?$"],
        "trailer": [r"co-authored-by:\s*codex\b", r"noreply@openai\.com"],
        "body": [r"chatgpt\.com/codex", r"\bcodex\b.*\btask\b"],
        "branch": [r"^codex/"],
    },
    "copilot": {
        "login": [r"^copilot(-swe-agent)?(\[bot\])?$"],
        "trailer": [r"co-authored-by:\s*copilot\b"],
        "body": [r"copilot coding agent"],
        "branch": [r"^copilot/"],
    },
    "cursor": {
        "login": [r"^cursor(agent)?(\[bot\])?$"],
        "trailer": [r"co-authored-by:\s*cursor( agent)?\b", r"cursoragent@cursor\.com"],
        "body": [r"cursor\.com/(agents|background-agent)"],
        "branch": [r"^cursor/"],
    },
    "devin": {
        "login": [r"^devin-ai-integration(\[bot\])?$"],
        "trailer": [r"co-authored-by:\s*devin\b"],
        "body": [r"app\.devin\.ai"],
        "branch": [r"^devin/"],
    },
    "jules": {
        "login": [r"^google-labs-jules(\[bot\])?$"],
        "trailer": [r"co-authored-by:\s*jules\b"],
        "body": [r"jules\.google"],
        "branch": [r"^jules[-/]"],
    },
    "gemini": {
        "login": [r"^gemini-code-assist(\[bot\])?$"],
        "trailer": [r"co-authored-by:\s*gemini\b"],
        "body": [r"gemini cli"],
        "branch": [r"^gemini/"],
    },
}
_COMPILED = {
    agent: {src: [re.compile(p, re.I | re.M) for p in pats] for src, pats in srcs.items()}
    for agent, srcs in AGENT_PATTERNS.items()
}


@dataclass
class Attribution:
    agent: str                       # agent name | "unknown" | "conflict"
    sources: list[str] = field(default_factory=list)  # e.g. ["trailer:claude", "branch:claude"]


def attribute(
    author_login: str | None,
    head_branch: str | None,
    body: str | None = None,
    commit_messages: list[str] | None = None,
) -> Attribution:
    texts = {
        "login": [author_login or ""],
        "branch": [head_branch or ""],
        "body": [body or ""],
        "trailer": commit_messages or [],
    }
    votes: list[tuple[str, str]] = []
    for agent, srcs in _COMPILED.items():
        for src, pats in srcs.items():
            if any(p.search(t) for t in texts[src] for p in pats):
                votes.append((src, agent))
    agents = Counter(a for _, a in votes)
    srcs = sorted(f"{s}:{a}" for s, a in votes)
    if not agents:
        return Attribution("unknown", srcs)
    if len(agents) > 1:
        return Attribution("conflict", srcs)
    return Attribution(next(iter(agents)), srcs)


def run(cfg: Config, con) -> None:
    have_gh = con.execute(
        "select count(*) from information_schema.tables where table_name = 'gh_pr'"
    ).fetchone()[0]
    if have_gh:
        rows = con.execute(
            """select b.repo_name, b.pr_number, c.author_login, c.head_branch, g.body,
                      (select list(m.message) from gh_commit m
                        where m.repo_name = b.repo_name and m.pr_number = b.pr_number) as msgs
               from pr_spec_bundle b
               join pr_candidates c using (repo_name, pr_number)
               left join gh_pr g using (repo_name, pr_number)"""
        ).fetchall()
    else:
        print("  (gh_pr missing: attributing from PR metadata only; run `make mine` first)")
        rows = con.execute(
            """select b.repo_name, b.pr_number, c.author_login, c.head_branch, null, null
               from pr_spec_bundle b join pr_candidates c using (repo_name, pr_number)"""
        ).fetchall()

    out = [(r, n, (a := attribute(login, br, body, msgs)).agent, a.sources)
           for r, n, login, br, body, msgs in rows]
    con.execute("create or replace temp table _att(repo_name varchar, pr_number int, "
                "agent_raw varchar, sources varchar[])")
    con.executemany("insert into _att values (?,?,?,?)", out)
    k = int(cfg["agent"]["min_prs_per_agent"])
    replace_table(
        con,
        "pr_agent",
        f"""
        select *, case when agent_raw in ('unknown', 'conflict') then agent_raw
                       when count(*) over (partition by agent_raw) < {k} then 'other'
                       else agent_raw end as agent
        from _att
        """,
    )
    for agent, n, repos in con.execute(
        "select agent, count(*), count(distinct repo_name) from pr_agent group by 1 order by 2 desc"
    ).fetchall():
        print(f"  {n:>6} PRs  {repos:>4} repos  {agent}")
