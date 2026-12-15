"""S2: link each candidate PR to the spec files that guided it.

    pr_spec_link   one row per (PR, spec file the PR touches)
    pr_spec_bundle one row per PR: the guidance bundle we score in S5

Rules (see docs/03-stages.md#s2 and docs/decisions.md D3–D5):
  * a "guidance spec" is a touched spec file whose role is not `living` (a
    post-hoc merged summary) or `config` (a template), that was not removed,
    and that is not a stub (is_tiny / unfilled placeholder / lorem);
  * Tier A = co-change + an explicit reference (spec_links `pr` ref whose number
    equals the PR, or the spec's Feature Branch header equals the PR head branch);
    Tier B = co-change only;
  * spec_mode = 'proposal' if the PR adds/modifies a feature/change-proposal spec,
    else 'archive' (e.g. OpenSpec archive moves that also carry code).
"""
from __future__ import annotations

from rq3.config import Config
from rq3.db import record_funnel, replace_table


def run(cfg: Config, con) -> None:
    stub = " or ".join(f"coalesce(scf.{c}, 0) = 1" for c in cfg["filter"]["drop_flags"])

    # One spec_files row per (repo, path): the census can hold the same path
    # from more than one blob URL; keep the most recently committed one.
    replace_table(
        con,
        "spec_file_dedup",
        """
        select * from raw_spec_files
        qualify row_number() over (
            partition by repo_name, file_path order by file_last_commit_at desc nulls last) = 1
        """,
    )
    replace_table(
        con,
        "spec_pr_ref",
        r"""
        select distinct spec_url_sha16,
               try_cast(regexp_extract(target, '(\d+)$', 1) as int) as pr_number
        from raw_spec_links where rel = 'pr'
        """,
    )
    replace_table(
        con,
        "pr_spec_link",
        f"""
        select c.repo_name, c.pr_number, sf.file_url_sha16, f.file_path, f.change_status,
               f.additions as spec_additions, f.deletions as spec_deletions,
               sf.spec_tool, sf.spec_role, sf.feature_branch,
               scf.n_words, scf.n_code_fences, scf.n_tables, scf.n_mermaid,
               scf.has_acceptance_criteria, scf.has_edge_cases, scf.has_gherkin, scf.has_ears,
               scf.has_success_criteria, scf.has_user_story,
               scf.file_url_sha16 is null as features_missing,
               ({stub}) as is_stub,
               r.pr_number is not null as has_pr_ref,
               coalesce(sf.feature_branch = c.head_branch, false) as branch_match,
               (sf.spec_role not in ('living', 'config')
                  and f.change_status <> 'removed'
                  and not ({stub})) as is_guidance
        from pr_candidates c
        join raw_pr_files f on f.repo_name = c.repo_name and f.pr_number = c.pr_number
        join spec_file_dedup sf on sf.repo_name = f.repo_name and sf.file_path = f.file_path
        left join raw_spec_content_features scf on scf.file_url_sha16 = sf.file_url_sha16
        left join spec_pr_ref r on r.spec_url_sha16 = sf.file_url_sha16
                               and r.pr_number = c.pr_number
        where f.is_spec = 1
        """,
    )
    replace_table(
        con,
        "pr_spec_bundle",
        """
        select repo_name, pr_number,
               count(*) as n_guidance_specs,
               list(file_url_sha16 order by file_path) as spec_ids,
               list(file_path order by file_path) as spec_paths,
               sum(coalesce(n_words, 0)) as spec_words,
               case when bool_or(has_pr_ref or branch_match) then 'A' else 'B' end as link_tier,
               case when bool_or(spec_role in ('feature', 'change_proposal', 'na')
                                 and change_status in ('added', 'modified'))
                    then 'proposal' else 'archive' end as spec_mode,
               bool_or(change_status = 'added') as spec_added_in_pr,
               mode(spec_tool) as spec_tool,
               -- "what to build" controls, from SpecMine's parsed features
               max(coalesce(has_acceptance_criteria, 0)) as what_acceptance,
               max(coalesce(has_edge_cases, 0)) as what_edge_cases,
               max(greatest(coalesce(has_gherkin, 0), coalesce(has_ears, 0))) as what_formal,
               max(coalesce(has_success_criteria, 0)) as what_success,
               bool_or(features_missing) as any_features_missing
        from pr_spec_link
        where is_guidance
        group by all
        """,
    )
    n = "select count(distinct (repo_name, pr_number)), count(distinct repo_name) from "
    steps = [
        ("S1 candidates", n + "pr_candidates"),
        ("+ touches a spec in spec_files", n + "pr_spec_link"),
        ("+ >=1 non-living, non-config, not-removed spec",
         n + "pr_spec_link where spec_role not in ('living','config') "
             "and change_status <> 'removed'"),
        ("+ >=1 non-stub guidance spec (= pr_spec_bundle)", n + "pr_spec_bundle"),
        ("  of which Tier A (explicit reference)", n + "pr_spec_bundle where link_tier = 'A'"),
        ("  of which spec_mode = proposal", n + "pr_spec_bundle where spec_mode = 'proposal'"),
    ]
    for label, prs, repos in record_funnel(con, "s2_link", steps):
        print(f"  {prs:>6} PRs  {repos:>4} repos  {label}")
