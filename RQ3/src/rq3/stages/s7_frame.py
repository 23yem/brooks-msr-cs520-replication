"""S7a: build the one-row-per-PR analysis frame -> data/frame.parquet + data/frame.csv.

R reads the CSV.

The column names here are the contract with analysis/model.R; change both together.
"""
from __future__ import annotations

from rq3.config import Config

FRAME_SQL = """
select b.repo_name, b.pr_number,
       -- outcome (S6)
       f.fixes_30d, f.fixes_14d, f.fixes_90d, f.samefile_fixes_30d, f.reverts_30d,
       -- exposure of interest (S5) and agent (S4)
       s.score as how_detail, s.mean as how_detail_mean, s.spread as score_spread,
       a.agent,
       -- spec controls (S2)
       b.spec_words, b.n_guidance_specs, b.link_tier, b.spec_mode, b.spec_tool,
       b.what_acceptance + b.what_edge_cases + b.what_formal + b.what_success as what_detail,
       -- PR controls (S1, S3)
       c.additions + c.deletions as pr_churn, c.n_code_files, g.n_reviews, g.n_review_threads,
       date_trunc('month', c.merged_at) as merge_month,
       c.n_prs_in_repo,
       -- file churn before the PR (S7 baseline, D13); NULL if the repo log failed
       pb.baseline_churn,
       -- task_type + complexity (S7 controls, D20)
       pc.task_type, pc.complexity,
       -- spec truncated at scoring.max_spec_chars (robustness R9)
       coalesce(st.truncated, false) as spec_truncated
from pr_spec_bundle b
join pr_candidates c using (repo_name, pr_number)
join pr_agent a using (repo_name, pr_number)
join spec_score s using (repo_name, pr_number)
join pr_fixes f using (repo_name, pr_number)
left join gh_pr g using (repo_name, pr_number)
left join pr_baseline pb using (repo_name, pr_number)
left join pr_controls pc using (repo_name, pr_number)
left join spec_text st using (repo_name, pr_number)
where a.agent not in ('unknown', 'conflict')
"""


def run(cfg: Config, con) -> None:
    dest = cfg.path("db").parent / "frame.parquet"
    con.execute(f"copy ({FRAME_SQL}) to '{dest}' (format parquet)")
    # R reads the CSV with base R (arrow doesn't install here); merge_month is ISO date text.
    csv = dest.with_suffix(".csv")
    con.execute(f"copy ({FRAME_SQL}) to '{csv}' (format csv, header)")
    n = con.execute(f"select count(*) from read_parquet('{dest}')").fetchone()[0]
    print(f"  wrote {dest} ({n} PRs)")
