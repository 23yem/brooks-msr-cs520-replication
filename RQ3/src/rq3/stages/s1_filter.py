"""S1: PR-level inclusion funnel -> table pr_candidates.

Spec-level filters (stub specs, spec roles) live in S2 because they need the
spec link. Every step's count goes to the `funnel` table.
"""
from __future__ import annotations

from rq3.config import Config
from rq3.db import record_funnel, replace_table


def run(cfg: Config, con) -> None:
    f = cfg["filter"]
    cutoff = f"date '{f['mining_date']}' - interval {int(f['min_followup_days'])} day"
    replace_table(
        con,
        "pr_candidates",
        f"""
        select repo_name, pr_number, tool as sdd_tool, title, author_login, head_branch,
               base_branch, try_cast(created_at as timestamp) as created_at,
               try_cast(merged_at as timestamp) as merged_at,
               n_files, n_spec_files, n_code_files, n_code_outside, additions, deletions,
               n_prs_in_repo
        from raw_pull_requests
        where is_merged = 1
          and touches_code = 1
          and try_cast(merged_at as timestamp) <= {cutoff}
        -- a PR can be discovered under two SDD tools; keep one row per PR
        qualify row_number() over (partition by repo_name, pr_number order by tool) = 1
        """,
    )
    base = "select count(distinct (repo_name, pr_number)), count(distinct repo_name) " \
           "from raw_pull_requests"
    steps = [
        ("all spec-touching PRs (deduplicated)", base),
        ("merged", base + " where is_merged = 1"),
        ("+ changes code outside spec dir", base + " where is_merged = 1 and touches_code = 1"),
        (f"+ merged >= {f['min_followup_days']}d before {f['mining_date']}",
         "select count(*), count(distinct repo_name) from pr_candidates"),
    ]
    for label, n, r in record_funnel(con, "s1_filter", steps):
        print(f"  {n:>6} PRs  {r:>4} repos  {label}")
