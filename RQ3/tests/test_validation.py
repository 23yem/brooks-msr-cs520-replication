import copy
import csv

import pytest

from rq3 import config
from rq3.sampling import allocate, stratified_sample
from rq3.validation import save_sample, v1_links, v2_agents, v3_detail, v4_fixes, v5_recall


def test_allocate_hits_total_with_floors():
    sizes = {"big": 2000, "mid": 1000, "rare1": 30, "rare2": 5}
    a = allocate(sizes, 100, floor=8)
    assert sum(a.values()) == 100
    assert a["rare1"] == 8 and a["rare2"] == 5          # floor, capped at stratum size
    assert abs(a["big"] - 2 * a["mid"]) <= 1


def test_allocate_never_exceeds_population():
    assert allocate({"a": 3, "b": 4}, 100) == {"a": 3, "b": 4}


def test_stratified_sample_size_is_exact():
    items = [(f"c{i}", "c") for i in range(500)] + [(f"r{i}", "r") for i in range(20)]
    rows = stratified_sample(items, 50, seed=520, min_per_stratum=10)
    assert len(rows) == 50
    assert sum(r["stratum"] == "r" for r in rows) == 10


@pytest.fixture
def vcfg(cfg, tmp_path):
    raw = copy.deepcopy(cfg.raw)
    raw["paths"]["annotation"] = str(tmp_path / "ann")
    raw["validation"]["V2"] = {"n": 4, "min_per_stratum": 1, "annotators": ["me"]}
    raw["validation"]["V3"] = {"n": 3, "min_per_stratum": 1, "annotators": ["me"]}
    return config.Config(raw)


def _read(path):
    with open(path) as f:
        return list(csv.DictReader(f))


def test_save_sample_refuses_redraw_and_keeps_labels(vcfg):
    rows = [{"item_id": "a#1", "stratum": "s", "p_incl": 1.0, "seed": 520}]
    save_sample(vcfg, "VX", rows, ["item_id", "label", "note"], ["me"])
    lp = vcfg.path("annotation") / "labels" / "VX_me.csv"
    assert _read(lp) == [{"item_id": "a#1", "label": "", "note": ""}]
    lp.write_text("item_id,label,note\na#1,implements,\n")
    save_sample(vcfg, "VX", rows, ["item_id", "label", "note"], ["me"])   # same draw: ok
    assert "implements" in lp.read_text()
    with pytest.raises(SystemExit):
        save_sample(vcfg, "VX", [{**rows[0], "item_id": "b#2"}], ["item_id"], ["me"])


def test_v2_draw_writes_manifest_with_urls_and_template(vcfg, con):
    con.execute("""create table pr_agent as select * from (values
        ('a/x', 1, 'claude'), ('a/x', 2, 'claude'), ('b/y', 7, 'unknown'),
        ('b/y', 8, 'codex'), ('c/z', 9, 'claude')) t(repo_name, pr_number, agent)""")
    con.execute("""create table gh_pr as select repo_name, pr_number,
        case when pr_number = 9 then 'missing' else 'ok' end as status from pr_agent""")
    v2_agents.draw(vcfg, con)
    m = _read(vcfg.path("annotation") / "samples" / "V2.csv")
    assert len(m) == 4 and "c/z#9" not in {r["item_id"] for r in m}
    assert {r["stratum"] for r in m} == {"claude", "unknown", "codex"}
    assert all(r["url"] == "https://github.com/{}/pull/{}".format(*r["item_id"].split("#"))
               for r in m)
    labels = _read(vcfg.path("annotation") / "labels" / "V2_me.csv")
    assert list(labels[0]) == ["item_id", "true_agent", "evidence_url", "note"]
    assert sorted(r["item_id"] for r in labels) == sorted(r["item_id"] for r in m)


def test_v3_draws_scored_analysis_prs_by_score_without_leaking_it(vcfg, con):
    con.execute("""create table pr_agent as select * from (values ('a/x', 1, 'claude'),
        ('a/x', 2, 'codex'), ('b/y', 3, 'unknown'), ('b/y', 4, 'claude'),
        ('c/z', 5, 'claude')) t(repo_name, pr_number, agent)""")
    con.execute("""create table spec_score as select * from (values ('a/x', 1, 3),
        ('a/x', 2, 0), ('b/y', 3, 1), ('b/y', 4, null), ('c/z', 5, 3))
        t(repo_name, pr_number, score)""")
    v3_detail.draw(vcfg, con)
    m = _read(vcfg.path("annotation") / "samples" / "V3.csv")
    ids = {r["item_id"] for r in m}
    assert len(m) == 3 and not ids & {"b/y#3", "b/y#4"}  # unknown agent, unscored
    assert {r["stratum"] for r in m} == {"llm0", "llm3"}
    labels = _read(vcfg.path("annotation") / "labels" / "V3_me.csv")
    assert list(labels[0]) == ["item_id", "score", "evidence_quote", "note"]


def test_salt_makes_sets_independent():
    ids = [f"r#{i}" for i in range(1000)]
    a = {r["item_id"] for r in stratified_sample(((i, "s") for i in ids), 50, 520, salt="V2")}
    b = {r["item_id"] for r in stratified_sample(((i, "s") for i in ids), 50, 520, salt="V5")}
    assert len(a & b) < 15        # ~2.5 expected by chance; identical without the salt


def test_v1_draw_strata_are_pr_tiers_and_dedupes(vcfg, con):
    raw = copy.deepcopy(vcfg.raw)
    raw["validation"]["V1"] = {"n": 3, "min_per_stratum": 1, "annotators": ["me"]}
    c = config.Config(raw)
    con.execute("""create table pr_spec_link as select * from (values
        ('a/x', 1, 's1', 'specs/a.md', true), ('a/x', 1, 's1', 'specs/a.md', true),
        ('a/x', 1, 's9', 'specs/z.md', false), ('b/y', 7, 's2', 'specs/b.md', true),
        ('b/y', 7, 's3', 'specs/c.md', true), ('c/z', 9, 's4', 'specs/d.md', true))
        t(repo_name, pr_number, file_url_sha16, file_path, is_guidance)""")
    con.execute("""create table pr_spec_bundle as select * from (values
        ('a/x', 1, 'A'), ('b/y', 7, 'B'), ('c/z', 9, 'B')) t(repo_name, pr_number, link_tier)""")
    con.execute("""create table pr_fixes as select * from (values ('a/x', 1), ('b/y', 7),
        ('c/z', 9)) t(repo_name, pr_number)""")
    con.execute("""create table pr_agent as select * from (values ('a/x', 1, 'claude'),
        ('b/y', 7, 'codex'), ('c/z', 9, 'unknown')) t(repo_name, pr_number, agent)""")
    v1_links.draw(c, con)
    m = _read(c.path("annotation") / "samples" / "V1.csv")
    # one row per PR (b/y#7 has two links, one is picked); c/z#9 has no named agent
    assert sorted((r["item_id"].split(":")[0], r["stratum"], r["n_links"]) for r in m) == [
        ("a/x#1", "A", "1"), ("b/y#7", "B", "2")]
    assert next(r for r in m if r["stratum"] == "B")["item_id"] in {"b/y#7:s2", "b/y#7:s3"}
    assert {r["url"] for r in m} == {"https://github.com/a/x/pull/1/files",
                                     "https://github.com/b/y/pull/7/files"}
    assert next(r["spec_path"] for r in m if r["item_id"] == "a/x#1:s1") == "specs/a.md"


def _fix_tables(con):
    con.execute("""create table fix_commit as select * from (values
        ('a/x', 1, 'f1', 3.0, 'fix', true), ('a/x', 1, 'f2', 45.0, 'fix', true),
        ('a/x', 1, 'o1', 5.0, 'other', false), ('b/y', 7, 'f3', 10.0, 'fix', false),
        ('b/y', 7, 'f4', 29.0, 'fix', true))
        t(repo_name, pr_number, sha, days_after_merge, class, szz)""")
    con.execute("""create table gh_followup_commit as select repo_name, pr_number, sha,
        'subject ' || sha || chr(10) || 'body' as message from fix_commit""")
    con.execute("""create table pr_fixes as select * from (values ('a/x', 1), ('b/y', 7))
        t(repo_name, pr_number)""")
    con.execute("""create table pr_agent as select * from (values ('a/x', 1, 'claude'),
        ('b/y', 7, 'codex'), ('c/z', 9, 'unknown')) t(repo_name, pr_number, agent)""")
    con.execute("insert into pr_fixes values ('c/z', 9)")
    con.execute("insert into fix_commit values ('c/z', 9, 'f9', 1.0, 'fix', true)")


def test_v4_draws_only_szz_fixes_in_primary_window(vcfg, con):
    raw = copy.deepcopy(vcfg.raw)
    raw["validation"]["V4"] = {"n": 10, "annotators": ["me"]}
    c = config.Config(raw)
    _fix_tables(con)
    v4_fixes.draw(c, con)
    m = _read(c.path("annotation") / "samples" / "V4.csv")
    assert sorted(r["item_id"] for r in m) == ["a/x#1@f1", "b/y#7@f4"]   # f2: day 45
    r = next(r for r in m if r["item_id"] == "a/x#1@f1")
    assert (r["url"], r["pr_url"]) == ("https://github.com/a/x/commit/f1",
                                       "https://github.com/a/x/pull/1")
    labels = _read(c.path("annotation") / "labels" / "V4_me.csv")
    assert list(labels[0]) == ["item_id", "is_defect_fix", "fixes_pr_code", "note"]


def test_v5_lists_followups_in_window_without_verdicts(vcfg, con):
    raw = copy.deepcopy(vcfg.raw)
    raw["validation"]["V5"] = {"n": 2, "annotators": ["me"]}
    c = config.Config(raw)
    _fix_tables(con)
    v5_recall.draw(c, con)
    m = {r["item_id"]: r for r in _read(c.path("annotation") / "samples" / "V5.csv")}
    assert {k: r["n_followups"] for k, r in m.items()} == {"a/x#1": "2", "b/y#7": "2"}
    fu = _read(c.path("annotation") / "samples" / "V5_followups.csv")
    assert [(r["item_id"], r["sha"], r["subject"]) for r in fu] == [
        ("a/x#1", "f1", "subject f1"), ("a/x#1", "o1", "subject o1"),
        ("b/y#7", "f3", "subject f3"), ("b/y#7", "f4", "subject f4")]
    assert set(fu[0]) == {"item_id", "sha", "url", "days_after_merge", "subject"}
    labels = _read(c.path("annotation") / "labels" / "V5_me.csv")
    assert list(labels[0]) == ["pr_id", "fix_shas", "note"]
