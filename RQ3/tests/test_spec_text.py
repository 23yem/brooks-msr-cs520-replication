import os
import subprocess

import pytest

from rq3.stages.s5_spec_text import Git, PRSpec, build_bundle, resolve_version, sibling_dirs


def _g(repo, *args):
    return subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@t",
                           "-c", "commit.gpgsign=false", *args],
                          capture_output=True, text=True, check=True).stdout.strip()


def _commit(repo, files, msg):
    for name, text in files.items():
        p = os.path.join(repo, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)
    _g(repo, "add", "-A")
    _g(repo, "commit", "-q", "-m", msg)
    return _g(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path):
    r = str(tmp_path)
    _g(r, "init", "-q", "-b", "main")
    return r


def test_base_version_wins_when_spec_preexists(repo):
    base = _commit(repo, {"specs/001/spec.md": "OLD", "x.py": ""}, "base")
    c1 = _commit(repo, {"specs/001/spec.md": "EDITED IN PR"}, "pr")
    pr = PRSpec(1, base, None, [c1], ["specs/001/spec.md"])
    sha, text, rule = resolve_version(Git(repo), pr, "specs/001/spec.md")
    assert (sha, text, rule) == (base, "OLD", "base")


def test_first_add_when_spec_is_new_in_pr(repo):
    base = _commit(repo, {"x.py": ""}, "base")
    c1 = _commit(repo, {"y.py": "1"}, "pr: code first")
    c2 = _commit(repo, {"specs/002/spec.md": "V1"}, "pr: add spec")
    _commit(repo, {"specs/002/spec.md": "V2 rewritten to match code"}, "pr: edit spec")
    sha, text, rule = resolve_version(Git(repo), PRSpec(2, base, None, [c1, c2],
                                                        ["specs/002/spec.md"]),
                                      "specs/002/spec.md")
    assert (sha, text, rule) == (c2, "V1", "first_add")


def test_merge_fallback_when_pr_commits_unreachable(repo):
    base = _commit(repo, {"x.py": ""}, "base")
    squash = _commit(repo, {"specs/003/spec.md": "SQUASHED"}, "squash merge")
    pr = PRSpec(3, base, squash, ["deadbeef" * 5], ["specs/003/spec.md"])
    _, text, rule = resolve_version(Git(repo), pr, "specs/003/spec.md")
    assert (text, rule) == ("SQUASHED", "merge")


def test_missing_everywhere(repo):
    base = _commit(repo, {"x.py": ""}, "base")
    assert resolve_version(Git(repo), PRSpec(4, base, None, [], ["nope.md"]),
                           "nope.md")[2] == "missing"


def test_openspec_siblings_from_spec_dir_and_change_root(repo):
    base = _commit(repo, {"x.py": ""}, "base")
    c1 = _commit(repo, {
        "openspec/changes/add-auth/proposal.md": "PROPOSAL",
        "openspec/changes/add-auth/tasks.md": "TASKS",
        "openspec/changes/add-auth/specs/auth/spec.md": "SPEC",
        "openspec/changes/add-auth/notes.txt": "ignored",
    }, "pr")
    b = build_bundle(Git(repo), PRSpec(5, base, None, [c1],
                                       ["openspec/changes/add-auth/specs/auth/spec.md"]))
    assert b.files == ["openspec/changes/add-auth/specs/auth/spec.md",
                       "openspec/changes/add-auth/proposal.md",
                       "openspec/changes/add-auth/tasks.md"]
    assert b.rules == ["first_add"] and "PROPOSAL" in b.text and "ignored" not in b.text


def test_sibling_dirs():
    assert sibling_dirs("specs/001-x/spec.md") == ["specs/001-x"]
    assert sibling_dirs("openspec/changes/archive/2026-01-01-x/specs/a/spec.md") == [
        "openspec/changes/archive/2026-01-01-x/specs/a", "openspec/changes/archive/2026-01-01-x"]
