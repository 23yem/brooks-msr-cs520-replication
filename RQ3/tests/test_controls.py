import pytest

from rq3.stages import s1_filter, s7_controls
from rq3.stages.s7_controls import classify_task, dir_key


@pytest.mark.parametrize("title,want", [
    ("feat(web): implement four-tier component architecture", "feature"),
    ("fix(viewer): reduce list item spacing", "bugfix"),
    ("feat：行情分析板块展示", "feature"),
    ("[Feature] hide axes when series is empty", "feature"),
    ("Refactor services, enhance tests", "refactor"),
    ("docs: update readme", "docs"),
    ("ci: gate publish on smoke + tests", "infra"),
    ("chore: bump deps", "infra"),
    ("test: add cases", "other"),          # prefix beats the "add" keyword
    ("Add MCP e2e tests, fix sign-out CSRF", "bugfix"),   # keyword order: bugfix first
    ("Promote dev to main", "infra"),
    ("Alert flapping", "other"),
    ("修改咨询模块", "other"),
    ("Prefix the thing", "other"),         # "fix" inside a word is not a keyword
    (None, "other"),
])
def test_classify_task(cfg, title, want):
    assert classify_task(title, cfg) == want


def test_dir_key_truncates_and_ignores_filename():
    assert dir_key("src/a/b/c.py", 2) == "src/a"
    assert dir_key("setup.py", 2) == ""
    assert dir_key("src/x.py", 2) == "src"


def test_controls_stage_one_row_per_candidate(con, cfg):
    s1_filter.run(cfg, con)
    s7_controls.run(cfg, con)
    rows = con.execute("select repo_name, pr_number, task_type, complexity "
                       "from pr_controls order by 1, 2").fetchall()
    # fixture title is 't' -> other; each PR has one code file in one dir
    assert [r[:2] for r in rows] == [("a/x", 1), ("b/y", 7), ("b/y", 8)]
    assert {r[2] for r in rows} == {"other"}
    assert con.execute("select n_prs from funnel where stage='s7_controls' and step=0"
                       ).fetchone()[0] == 3
    s7_controls.run(cfg, con)   # idempotent
    assert con.execute("select count(*) from pr_controls").fetchone()[0] == 3
