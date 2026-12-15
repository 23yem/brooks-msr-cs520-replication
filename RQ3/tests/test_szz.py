"""SZZ on a real throwaway git repo:

    base ──► P1 (PR: adds login) ──► P2 (PR: adds tests) ──► … fixes on main
"""
import os
import subprocess

import pytest

from rq3.stages.s6_fixes import parse_diff, szz_blamed_commits, szz_blames_pr


class Repo:
    def __init__(self, path):
        self.path = str(path)
        self.git("init", "-q", "-b", "main")

    def git(self, *args):
        return subprocess.run(
            ["git", "-C", self.path, "-c", "user.name=t", "-c", "user.email=t@t",
             "-c", "commit.gpgsign=false", *args],
            capture_output=True, text=True, check=True).stdout.strip()

    def commit(self, files: dict[str, str], msg: str) -> str:
        for name, text in files.items():
            p = os.path.join(self.path, name)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as f:
                f.write(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", msg)
        return self.git("rev-parse", "HEAD")


BASE = "import os\n\ndef helper():\n    return 1\n"
LOGIN = BASE + "\ndef login(token):\n    return token.strip()\n"


@pytest.fixture
def repo(tmp_path):
    r = Repo(tmp_path)
    r.base = r.commit({"app/auth.py": BASE}, "base")
    r.p1 = r.commit({"app/auth.py": LOGIN}, "P1: add login")
    r.p2 = r.commit({"tests/test_auth.py": "def test(): pass\n"}, "P2: tests")
    return r


def test_fix_of_pr_line_is_blamed_on_pr(repo):
    fix = repo.commit({"app/auth.py": LOGIN.replace("token.strip()", "(token or '').strip()")},
                      "fix: null token")
    assert szz_blamed_commits(repo.path, fix, ["app/auth.py"]) == {repo.p1}
    assert szz_blames_pr(repo.path, fix, ["app/auth.py"], {repo.p1, repo.p2})


def test_fix_of_pre_existing_line_is_not_blamed_on_pr(repo):
    fix = repo.commit({"app/auth.py": LOGIN.replace("return 1", "return 2")}, "fix helper")
    assert not szz_blames_pr(repo.path, fix, ["app/auth.py"], {repo.p1, repo.p2})


def test_whitespace_only_change_is_ignored(repo):
    fix = repo.commit({"app/auth.py": LOGIN.replace("    return token", "    return  token")},
                      "fix spacing")
    assert szz_blamed_commits(repo.path, fix, ["app/auth.py"]) == set()


def test_comment_only_hunk_is_ignored(repo):
    with_comment = LOGIN + "# TODO handle expiry\n"
    c = repo.commit({"app/auth.py": with_comment}, "P3 comment")
    fix = repo.commit({"app/auth.py": LOGIN + "# expiry handled upstream\n"}, "fix comment")
    assert c not in szz_blamed_commits(repo.path, fix, ["app/auth.py"])


def test_pure_addition_has_no_blame(repo):
    fix = repo.commit({"app/auth.py": LOGIN + "\ndef logout():\n    pass\n"}, "fix: add logout")
    assert szz_blamed_commits(repo.path, fix, ["app/auth.py"]) == set()


def test_rename_then_fix_blames_through_old_path(repo):
    repo.git("mv", "app/auth.py", "app/login.py")
    repo.git("commit", "-q", "-m", "rename")
    fix = repo.commit({"app/login.py": LOGIN.replace("token.strip()", "token.lower()")},
                      "fix: lowercase")
    assert szz_blames_pr(repo.path, fix, ["app/login.py"], {repo.p1})


def test_files_filter_limits_scope(repo):
    fix = repo.commit({"app/auth.py": LOGIN.replace("token.strip()", "token")}, "fix")
    assert szz_blamed_commits(repo.path, fix, ["other.py"]) == set()


def test_parse_diff_ranges():
    d = ("diff --git a/x.py b/x.py\n--- a/x.py\n+++ b/x.py\n"
         "@@ -3,2 +3 @@\n-a\n-b\n+c\n@@ -9 +8,0 @@\n-d\n@@ -12,0 +11 @@\n+e\n")
    hs = parse_diff(d)
    assert [(h.start, h.length, h.removed) for h in hs] == [(3, 2, ["a", "b"]), (9, 1, ["d"]),
                                                            (12, 0, [])]


def test_since_range_gives_same_answer_and_drops_boundary(repo):
    fix = repo.commit({"app/auth.py": LOGIN.replace("token.strip()", "(token or '').strip()")},
                      "fix: null token")
    assert szz_blamed_commits(repo.path, fix, ["app/auth.py"], since_sha=repo.base) == {repo.p1}
    # a pre-PR line blamed within base..fix^ is a boundary, never a PR commit
    fix2 = repo.commit({"app/auth.py": LOGIN.replace("return 1", "return 3")
                        .replace("token.strip()", "(token or '').strip()")}, "fix helper")
    assert repo.base not in szz_blamed_commits(repo.path, fix2, ["app/auth.py"],
                                               since_sha=repo.base)
