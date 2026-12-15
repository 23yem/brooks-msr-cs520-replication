"""S7: task_type and complexity controls (D20).

    pr_controls  one row per candidate PR: task_type, n_code_dirs, complexity

Both are rules over data we already have; no LLM calls.
- task_type comes from the PR title only (config `controls`): a conventional-commit prefix,
  then keyword rules, then "other". It never looks at the spec, so it can't absorb the
  exposure (how-detail) by construction.
- complexity = distinct directories (truncated to `controls.complexity_dir_depth` levels)
  among the PR's non-deleted code files: how many parts of the codebase the task spans.
  PR size (churn, file count) is already a separate control. Spec-derived measures (task
  lines, requirement headings) are not used: they measure spec detail, the exposure.
"""
from __future__ import annotations

import re
from functools import lru_cache

from rq3.config import Config
from rq3.db import record_funnel, replace_table

_PREFIX = re.compile(r"^\s*[\[(]?\s*([A-Za-z]+)\s*(?:\([^)]*\))?\s*!?\s*[\])]?\s*[:：]")
_BRACKET = re.compile(r"^\s*\[\s*([A-Za-z]+)\s*\]")


@lru_cache(maxsize=8)
def _rules(prefixes: tuple, keywords: tuple):
    pre = {w.lower(): t for t, ws in prefixes for w in ws}
    kw = [(t, re.compile(rf"(?<![A-Za-z0-9])(?:{pat})(?![A-Za-z0-9])", re.I))
          for t, pat in keywords]
    return pre, kw


def classify_task(title: str | None, cfg: Config) -> str:
    c = cfg["controls"]
    pre, kw = _rules(tuple((t, tuple(ws)) for t, ws in c["prefixes"].items()),
                     tuple((t, p) for t, p in c["keywords"]))
    title = title or ""
    m = _PREFIX.match(title) or _BRACKET.match(title)
    if m and m.group(1).lower() in pre:
        return pre[m.group(1).lower()]
    for t, rx in kw:
        if rx.search(title):
            return t
    return "other"


def dir_key(path: str, depth: int) -> str:
    return "/".join(path.split("/")[:-1][:depth])


def run(cfg: Config, con) -> None:
    c = cfg["controls"]
    depth = int(c["complexity_dir_depth"])
    types = c["task_types"]
    titles = con.execute("select repo_name, pr_number, title from pr_candidates").fetchall()
    dirs: dict[tuple, set] = {}
    for repo, n, path in con.execute(
            "select f.repo_name, f.pr_number, f.file_path from raw_pr_files f "
            "join pr_candidates using (repo_name, pr_number) "
            "where f.is_code = 1 and f.change_status <> 'removed'").fetchall():
        dirs.setdefault((repo, n), set()).add(dir_key(path, depth))
    con.execute("create or replace temp table _controls(repo_name varchar, pr_number bigint,"
                " task_type varchar, n_code_dirs int)")
    con.executemany("insert into _controls values (?,?,?,?)",
                    [(r, n, classify_task(t, cfg), len(dirs.get((r, n), ())))
                     for r, n, t in titles])
    assert set(x[0] for x in con.execute("select distinct task_type from _controls").fetchall()
               ) <= set(types)
    n = replace_table(con, "pr_controls",
                      "select repo_name, pr_number, task_type, n_code_dirs, "
                      "n_code_dirs as complexity from _controls")
    # Nothing is dropped; the funnel records the rows and the PRs with no code dir.
    record_funnel(con, "s7_controls", [
        ("candidate PRs with controls",
         "select count(*), count(distinct repo_name) from pr_controls"),
        ("  of which no code directory (complexity 0)",
         "select count(*), count(distinct repo_name) from pr_controls where complexity = 0"),
    ])
    print(f"  pr_controls: {n} PRs")
    for t, k in con.execute(
            "select task_type, count(*) from pr_controls group by 1 order by 2 desc").fetchall():
        print(f"    {t:9s} {k}")
