import os
import subprocess
from datetime import UTC, datetime

from rq3.stages.s3_mine import LogCommit, PRWindow, assign_followups, git_log


def _commit(repo, files, msg, when):
    for name, text in files.items():
        p = os.path.join(repo, name)
        os.makedirs(os.path.dirname(p) or repo, exist_ok=True)
        with open(p, "w") as f:
            f.write(text)
    env = {**os.environ, "GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when}
    g = ["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@t",
         "-c", "commit.gpgsign=false"]
    subprocess.run(g + ["add", "-A"], check=True, env=env)
    subprocess.run(g + ["commit", "-q", "-m", msg], check=True, env=env)
    return subprocess.run(g + ["rev-parse", "HEAD"], capture_output=True, text=True,
                          check=True).stdout.strip()


def test_git_log_returns_commits_in_window_with_files(tmp_path):
    repo = str(tmp_path)
    subprocess.run(["git", "init", "-q", "-b", "main", repo], check=True)
    _commit(repo, {"a.py": "1"}, "base", "2026-01-01T00:00:00Z")
    s2 = _commit(repo, {"a.py": "2", "b.py": "x"}, "fix: a\n\nbody", "2026-01-05T00:00:00Z")
    _commit(repo, {"a.py": "3"}, "later", "2026-03-01T00:00:00Z")
    got = git_log(repo, "main", datetime(2026, 1, 2, tzinfo=UTC),
                  datetime(2026, 2, 1, tzinfo=UTC))
    assert [(c.sha, c.message, sorted(c.files)) for c in got] == [(s2, "fix: a\n\nbody",
                                                                  ["a.py", "b.py"])]


def _c(sha, day, files):
    return LogCommit(sha, "dev", datetime(2026, 1, day, tzinfo=UTC), "m", files)


def test_assign_followups_window_overlap_and_own_commits():
    merged = datetime(2026, 1, 10, tzinfo=UTC)
    pr = PRWindow(7, merged, {"src/a.py", "src/b.py"}, {"own1", "merge1"})
    commits = [
        _c("before", 9, ["src/a.py"]),          # before merge
        _c("own1", 11, ["src/a.py"]),           # PR's own commit
        _c("hit", 12, ["src/a.py", "README"]),  # counts, touched = a.py
        _c("other", 13, ["src/c.py"]),          # no overlap
        _c("late", 31, ["src/b.py"]),           # outside 14-day window
    ]
    got = assign_followups(commits, [pr], window_days=14)
    assert [(n, c.sha, t) for n, c, t in got] == [(7, "hit", ["src/a.py"])]
