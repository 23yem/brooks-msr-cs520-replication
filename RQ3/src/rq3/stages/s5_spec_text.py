"""S5a: the spec bundle text as the agent saw it -> table spec_text (decision D6).

Track A owns this; S5 scoring (Track B) only reads `spec_text`, never git.

For each guidance spec path in pr_spec_bundle:
  1. `base`      the version at the PR's base commit, if the file existed there;
  2. `first_add` else the version in the earliest PR commit that contains it;
  3. `merge`     else (squash-merged PR whose commits are unreachable even after
                 fetching refs/pull/N/head) the version at the merge commit.
Siblings that carry implementation guidance (plan.md, design.md, tasks.md, ...) are
added from the same directory and, for OpenSpec change specs, from the change root
(`.../changes/<id>/`), at the same commit as the spec.
"""
from __future__ import annotations

import os
import posixpath
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from tqdm import tqdm

from rq3.config import Config
from rq3.db import record_funnel
from rq3.stages.s3_mine import clone_repo

SIBLINGS = ("proposal.md", "plan.md", "design.md", "tasks.md", "requirements.md",
            "data-model.md", "research.md", "quickstart.md")
CHANGE_ROOT_RE = re.compile(r"^(.*?/changes/(?:archive/)?[^/]+)/")


class Git:
    def __init__(self, path: str):
        self.path = path

    def _run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-c", "core.commitGraph=false", "-C", self.path, *args],
                              capture_output=True, text=True, encoding="utf-8", errors="replace")

    def has_commit(self, sha: str | None) -> bool:
        return bool(sha) and self._run("cat-file", "-e", f"{sha}^{{commit}}").returncode == 0

    def show(self, sha: str, path: str) -> str | None:
        r = self._run("show", f"{sha}:{path}")
        return r.stdout if r.returncode == 0 else None

    def ls(self, sha: str, directory: str) -> set[str]:
        r = self._run("ls-tree", "--name-only", sha, directory.rstrip("/") + "/")
        return set(r.stdout.splitlines()) if r.returncode == 0 else set()

    def fetch_pr(self, number: int) -> bool:
        return self._run("fetch", "--quiet", "--filter=blob:none", "origin",
                         f"refs/pull/{number}/head").returncode == 0


@dataclass
class PRSpec:
    pr_number: int
    base_sha: str | None
    merge_sha: str | None
    commits: list[str]          # PR commits, oldest first
    spec_paths: list[str]


@dataclass
class Bundle:
    text: str = ""
    rules: list[str] = field(default_factory=list)   # one per spec path
    files: list[str] = field(default_factory=list)   # every file included
    missing: list[str] = field(default_factory=list)


def sibling_dirs(spec_path: str) -> list[str]:
    dirs = [posixpath.dirname(spec_path)]
    if m := CHANGE_ROOT_RE.match(spec_path):
        if m.group(1) not in dirs:
            dirs.append(m.group(1))
    return dirs


def resolve_version(git: Git, pr: PRSpec, path: str) -> tuple[str | None, str | None, str]:
    """-> (sha, text, rule) following D6."""
    if git.has_commit(pr.base_sha) and (t := git.show(pr.base_sha, path)) is not None:
        return pr.base_sha, t, "base"
    reachable = [c for c in pr.commits if git.has_commit(c)]
    if len(reachable) < len(pr.commits) and git.fetch_pr(pr.pr_number):
        reachable = [c for c in pr.commits if git.has_commit(c)]
    for c in reachable:
        if (t := git.show(c, path)) is not None:
            return c, t, "first_add"
    if git.has_commit(pr.merge_sha) and (t := git.show(pr.merge_sha, path)) is not None:
        return pr.merge_sha, t, "merge"
    return None, None, "missing"


def build_bundle(git: Git, pr: PRSpec) -> Bundle:
    b = Bundle()
    seen: set[str] = set()
    parts: list[str] = []
    for path in pr.spec_paths:
        sha, text, rule = resolve_version(git, pr, path)
        b.rules.append(rule)
        if text is None:
            b.missing.append(path)
            continue
        parts.append(f"===== {path} ({rule} @ {sha[:10]}) =====\n{text.strip()}")
        b.files.append(path)
        seen.add(path)
        for d in sibling_dirs(path):
            present = git.ls(sha, d)
            for name in SIBLINGS:
                sib = posixpath.join(d, name)
                if sib in present and sib not in seen and (t := git.show(sha, sib)):
                    parts.append(f"===== {sib} (sibling @ {sha[:10]}) =====\n{t.strip()}")
                    b.files.append(sib)
                    seen.add(sib)
    b.text = "\n\n".join(parts)
    return b


def run(cfg: Config, con) -> None:
    rows = con.execute("""
        select b.repo_name, b.pr_number, g.base_sha, g.merge_sha, b.spec_paths,
               (select list(sha order by committed_at) from gh_commit m
                 where m.repo_name = b.repo_name and m.pr_number = b.pr_number) as commits
        from pr_spec_bundle b join gh_pr g using (repo_name, pr_number)
        where g.status = 'ok' order by 1, 2""").fetchall()
    if lim := os.environ.get("RQ3_LIMIT"):
        rows = rows[: int(lim)]
    by_repo: dict[str, list[PRSpec]] = {}
    for repo, n, base, merge, paths, commits in rows:
        by_repo.setdefault(repo, []).append(PRSpec(n, base, merge, commits or [], paths))

    def work(repo: str):
        try:
            git = Git(clone_repo(cfg, repo))
        except subprocess.CalledProcessError:
            return [(repo, p.pr_number, None, 0, [], ["clone_failed"], p.spec_paths)
                    for p in by_repo[repo]]
        out = []
        for p in by_repo[repo]:
            b = build_bundle(git, p)
            out.append((repo, p.pr_number, b.text or None, len(b.text), b.files, b.rules,
                        b.missing))
        return out

    results = []
    with ThreadPoolExecutor(max_workers=int(os.environ.get("RQ3_CLONE_WORKERS", 8))) as pool:
        for chunk in tqdm(pool.map(work, by_repo), total=len(by_repo), desc="repos"):
            results += chunk

    max_chars = int(cfg["scoring"]["max_spec_chars"])
    con.execute("""create or replace table spec_text(repo_name varchar, pr_number int,
        text varchar, n_chars int, files varchar[], version_rules varchar[],
        missing varchar[], truncated boolean)""")
    con.executemany("insert into spec_text values (?,?,?,?,?,?,?,?)",
                    [(*r, r[3] > max_chars) for r in results])
    n = "select count(*), count(distinct repo_name) from spec_text"
    for label, prs, repos in record_funnel(con, "s5_spec_text", [
        ("PRs with gh_pr ok", n),
        ("+ text recovered for >=1 spec", n + " where text is not null"),
        ("  of which every spec recovered", n + " where text is not null and len(missing) = 0"),
        (f"  of which truncated at {max_chars} chars", n + " where truncated"),
    ]):
        print(f"  {prs:>6} PRs  {repos:>4} repos  {label}")
    for rule, k in con.execute("select r, count(*) from (select unnest(version_rules) r "
                               "from spec_text) group by 1 order by 2 desc").fetchall():
        print(f"  {k:>6} spec versions via {rule}")
