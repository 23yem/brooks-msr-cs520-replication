"""Tiny synthetic SpecMine: a few hand-written rows per table, written to Parquet
in a temp dir, so stage SQL runs in CI without the 2 GB download."""
from __future__ import annotations

import copy

import duckdb
import pytest

from rq3 import config, db

PRS = [
    # repo, pr, tool, merged, touches_code, merged_at, author, head_branch
    ("a/x", 1, "speckit", 1, 1, "2026-01-10T00:00:00Z", "alice", "001-login"),
    ("a/x", 2, "speckit", 1, 0, "2026-01-11T00:00:00Z", "alice", "002-docs"),     # no code
    ("a/x", 3, "speckit", 1, 1, "2026-10-30T00:00:00Z", "bob", "claude/fix"),    # too recent
    ("b/y", 7, "openspec", 1, 1, "2026-02-01T00:00:00Z", "carol", "codex/feat"),
    ("b/y", 7, "speckit", 1, 1, "2026-02-01T00:00:00Z", "carol", "codex/feat"),  # duplicate
    ("b/y", 8, "openspec", 1, 1, "2026-02-02T00:00:00Z", "carol", "archive"),
]
PR_FILES = [
    # repo, pr, path, status, is_spec
    ("a/x", 1, "specs/001-login/spec.md", "added", 1),
    ("a/x", 1, "src/login.py", "added", 0),
    ("b/y", 7, "openspec/changes/feat/specs/core/spec.md", "added", 1),
    ("b/y", 7, "openspec/specs/core/spec.md", "modified", 1),        # living: not guidance
    ("b/y", 8, "openspec/specs/core/spec.md", "modified", 1),        # living only
]
SPECS = [
    # sha16, repo, path, role, tool, feature_branch, is_tiny
    ("s1", "a/x", "specs/001-login/spec.md", "feature", "speckit", "001-login", 0),
    ("s2", "b/y", "openspec/changes/feat/specs/core/spec.md", "change_proposal", "openspec",
     None, 0),
    ("s3", "b/y", "openspec/specs/core/spec.md", "living", "openspec", None, 0),
]


@pytest.fixture
def cfg(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    c = duckdb.connect()
    c.execute("""create table pull_requests(tool varchar, repo_name varchar, pr_number int,
        title varchar, state varchar, is_merged int, merged_at varchar, created_at varchar,
        author_login varchar, head_branch varchar, base_branch varchar, n_files int,
        n_spec_files int, n_code_files int, n_code_outside int, additions int,
        deletions int, touches_code int, n_prs_in_repo int)""")
    for r, n, tool, m, tc, at, au, br in PRS:
        c.execute("insert into pull_requests values (?,?,?,'t','closed',?,?,?,?,?,'main',"
                  "2,1,1,1,10,2,?,3)", [tool, r, n, m, at, at, au, br, tc])
    c.execute("""create table pr_files(repo_name varchar, pr_number int, file_path varchar,
        change_status varchar, additions int, deletions int, is_spec int, is_code int)""")
    c.executemany("insert into pr_files values (?,?,?,?,5,0,?,1-?)",
                  [(*f, f[-1]) for f in PR_FILES])
    c.execute("""create table spec_files(file_url_sha16 varchar, repo_name varchar,
        file_path varchar, spec_role varchar, spec_tool varchar, feature_branch varchar,
        file_last_commit_at varchar)""")
    c.executemany("insert into spec_files values (?,?,?,?,?,?,'2026-01-01')",
                  [s[:6] for s in SPECS])
    c.execute("""create table spec_content_features as select * from (values
        ('s1', 300, 2, 0, 0, 1, 1, 0, 0, 1, 1, 0, 0, 0),
        ('s2', 120, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
        ('s3', 900, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0))
        t(file_url_sha16, n_words, n_code_fences, n_tables, n_mermaid, has_acceptance_criteria,
          has_edge_cases, has_gherkin, has_ears, has_success_criteria, has_user_story,
          is_tiny, has_unfilled_placeholder, has_lorem)""")
    c.execute("""create table spec_links as select * from (values
        (1, 's2', 'pr', '#7', 'commit_msg')) t(id, spec_url_sha16, rel, target, provenance)""")
    for t in ["pull_requests", "pr_files", "spec_files", "spec_content_features", "spec_links"]:
        c.execute(f"copy {t} to '{raw / t}.parquet' (format parquet)")
    c.close()

    base = config.load()
    raw_cfg = copy.deepcopy(base.raw)
    raw_cfg["paths"] = {"raw": str(raw), "db": str(tmp_path / "t.duckdb"),
                        "cache": str(tmp_path / "cache"),
                        "clones": str(tmp_path / "clones"), "reports": str(tmp_path / "rep")}
    return config.Config(raw_cfg)


@pytest.fixture
def con(cfg):
    conn = db.connect(cfg)
    yield conn
    conn.close()
