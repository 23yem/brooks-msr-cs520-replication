"""Pipeline stages. Each module exposes run(cfg, con) and owns the tables it writes:

    s0_download  -> data/raw/*.parquet
    s0_profile   -> reports/profile.md
    s1_filter    -> pr_candidates
    s2_link      -> pr_spec_link, pr_spec_bundle
    s3_mine      -> gh_pr, gh_commit, gh_review, gh_followup_commit
    s4_agent     -> pr_agent
    s5_spec_text -> spec_text
    s5_score     -> spec_score_raw, spec_score
    s6_fixes     -> fix_commit, pr_fixes
    s7_baseline  -> pr_baseline
    s7_controls  -> pr_controls
    s7_compare   -> reports/included_vs_excluded.md
    s7_frame     -> data/frame.parquet
"""
