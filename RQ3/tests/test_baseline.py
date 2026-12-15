import subprocess
from datetime import UTC, datetime

from test_followups import _commit

from rq3.stages import s1_filter, s2_link, s7_baseline
from rq3.stages.s3_mine import LogCommit
from rq3.stages.s7_baseline import PRBefore, count_baseline, exposure_days


def _c(sha, month, day, files):
    return LogCommit(sha, "dev", datetime(2026, month, day, tzinfo=UTC), "m", files)


def test_count_baseline_window_overlap_and_own_commits():
    pr = PRBefore(7, datetime(2026, 4, 1, tzinfo=UTC), {"src/a.py"}, {"own"})
    commits = [
        _c("old", 1, 1, ["src/a.py"]),       # more than 30 days before
        _c("hit1", 3, 5, ["src/a.py"]),
        _c("other", 3, 6, ["src/b.py"]),     # different file
        _c("hit2", 3, 20, ["src/a.py", "x"]),
        _c("own", 3, 30, ["src/a.py"]),      # the PR's own commit
        _c("after", 4, 2, ["src/a.py"]),     # after the PR was created
    ]
    assert count_baseline(commits, [pr], window_days=30) == {7: 2}


def test_stage_writes_pr_baseline_from_clone(con, cfg):
    s1_filter.run(cfg, con)
    s2_link.run(cfg, con)
    # a/x#1 was created 2026-01-10 and touches src/login.py; the 90-day window
    # starts 2025-10-12. b/y has no clone, so its PR gets NULL.
    repo = str(cfg.path("clones") / "a__x")
    subprocess.run(["git", "init", "-q", "-b", "main", repo], check=True)
    _commit(repo, {"src/login.py": "0"}, "too old", "2025-09-01T00:00:00Z")
    _commit(repo, {"src/login.py": "1"}, "in window", "2025-11-01T00:00:00Z")
    _commit(repo, {"README.md": "r"}, "other file", "2025-12-01T00:00:00Z")
    _commit(repo, {"src/login.py": "2"}, "in window", "2025-12-15T00:00:00Z")
    own = _commit(repo, {"src/login.py": "3"}, "PR commit", "2026-01-05T00:00:00Z")
    _commit(repo, {"src/login.py": "4"}, "after creation", "2026-01-20T00:00:00Z")
    con.execute("""create table gh_pr as select * from (values
        ('a/x', 1, 'ok', 'main', null), ('b/y', 7, 'ok', 'main', null))
        t(repo_name, pr_number, status, default_branch, merge_sha)""")
    con.execute("create table gh_commit as select 'a/x' repo_name, 1 pr_number, ? sha", [own])

    s7_baseline.run(cfg, con)
    got = con.execute("select repo_name, pr_number, n_baseline_commits, exposure_days, "
                      "baseline_churn from pr_baseline order by 1, 2").fetchall()
    # repo is older than the window -> full 90 days of exposure
    assert got == [("a/x", 1, 2, 90.0, 2 / (90 / 7)), ("b/y", 7, None, None, None)]


def test_exposure_is_cut_short_for_young_repos():
    created = datetime(2026, 4, 1, tzinfo=UTC)
    assert exposure_days(created, datetime(2025, 1, 1, tzinfo=UTC), 90, 7) == 90.0
    assert exposure_days(created, datetime(2026, 3, 22, tzinfo=UTC), 90, 7) == 10.0
    assert exposure_days(created, datetime(2026, 3, 31, tzinfo=UTC), 90, 7) == 7.0
