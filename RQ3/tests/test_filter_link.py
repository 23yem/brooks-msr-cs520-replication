from rq3.stages import s1_filter, s2_link


def test_filter_keeps_merged_code_prs_with_full_window_and_dedupes(con, cfg):
    s1_filter.run(cfg, con)
    got = con.execute("select repo_name, pr_number from pr_candidates order by 1, 2").fetchall()
    # PR 2 has no code, PR 3 is too recent, PR 7 appears twice in raw.
    assert got == [("a/x", 1), ("b/y", 7), ("b/y", 8)]


def test_funnel_is_recorded(con, cfg):
    s1_filter.run(cfg, con)
    rows = con.execute("select n_prs from funnel where stage='s1_filter' order by step").fetchall()
    assert [r[0] for r in rows] == [5, 5, 4, 3]


def test_link_excludes_living_specs_and_assigns_tiers(con, cfg):
    s1_filter.run(cfg, con)
    s2_link.run(cfg, con)
    rows = con.execute("""select repo_name, pr_number, n_guidance_specs, link_tier, spec_mode
                          from pr_spec_bundle order by 1, 2""").fetchall()
    # PR 8 only touches a living spec -> dropped.
    # PR 1: feature_branch == head_branch -> Tier A. PR 7: spec_links '#7' -> Tier A.
    assert rows == [("a/x", 1, 1, "A", "proposal"), ("b/y", 7, 1, "A", "proposal")]


def test_bundle_what_detail_controls(con, cfg):
    s1_filter.run(cfg, con)
    s2_link.run(cfg, con)
    acc, edge = con.execute("""select what_acceptance, what_edge_cases from pr_spec_bundle
                               where pr_number = 1""").fetchone()
    assert (acc, edge) == (1, 1)
