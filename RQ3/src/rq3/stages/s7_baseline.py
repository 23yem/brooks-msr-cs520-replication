"""S7: baseline churn control (D13).

    pr_baseline  one row per PR: n_baseline_commits, exposure_days, baseline_churn

Files that change often get "fixes" whatever the spec said. baseline_churn counts the
default-branch commits that touched at least one of the PR's code files in the
`baseline.window_days` days before the PR was *created* (before any of its work could
land), per week of exposure. Exposure is the window, cut short when the repo's first
commit falls inside it (floored at `baseline.min_exposure_days`), so a young repo
isn't diluted by weeks it didn't exist. The file set is the one S3/S6 use for the
outcome (code files the PR didn't delete), so the control measures the same files the
fixes are counted on. The PR's own commits never count.

Uses the S3 clones (data/clones); no network calls. A repo whose log fails gets NULL.
"""
from __future__ import annotations

import os
import subprocess
from bisect import bisect_left
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta

from tqdm import tqdm

from rq3.config import Config
from rq3.db import record_funnel
from rq3.stages.s3_mine import LogCommit, _err, _utc, git_log
from rq3.stages.s6_fixes import _git


@dataclass
class PRBefore:
    pr_number: int
    created_at: datetime
    code_files: set[str]
    own_shas: set[str]   # the PR's commits + its merge commit


def count_baseline(commits: list[LogCommit], prs: list[PRBefore], window_days: int
                   ) -> dict[int, int]:
    """pr_number -> distinct commits in [created_at - window, created_at) that touch at
    least one of the PR's code files, excluding the PR's own commits."""
    commits = sorted(commits, key=lambda c: c.committed_at)
    times = [c.committed_at for c in commits]
    span = timedelta(days=window_days)
    out = {}
    for pr in prs:
        lo, hi = bisect_left(times, pr.created_at - span), bisect_left(times, pr.created_at)
        out[pr.pr_number] = len({c.sha for c in commits[lo:hi]
                                 if c.sha not in pr.own_shas
                                 and not pr.code_files.isdisjoint(c.files)})
    return out


def exposure_days(created_at: datetime, repo_start: datetime, window: int, floor: int
                  ) -> float:
    """Days of history the count covers: the window, unless the repo is younger."""
    age = (created_at - repo_start).total_seconds() / 86400
    return max(float(floor), min(float(window), age))


def repo_start(repo_path: str, branch: str) -> datetime:
    """Committer date of the earliest root commit reachable from `branch`."""
    roots = _git(repo_path, "rev-list", "--max-parents=0", branch).split()
    dates = _git(repo_path, "log", "--no-walk", "--format=%cI", *roots).split()
    return min(datetime.fromisoformat(d) for d in dates)


def run(cfg: Config, con) -> None:
    window = int(cfg["baseline"]["window_days"])
    floor = int(cfg["baseline"]["min_exposure_days"])
    rows = con.execute("""
        select g.repo_name, g.pr_number, c.created_at, g.merge_sha, g.default_branch,
               (select list(sha) from gh_commit m
                 where m.repo_name = g.repo_name and m.pr_number = g.pr_number) as shas,
               (select list(file_path) from raw_pr_files f
                 where f.repo_name = g.repo_name and f.pr_number = g.pr_number
                   and f.is_code = 1 and f.change_status <> 'removed') as code_files
        from gh_pr g join pr_candidates c using (repo_name, pr_number)
        where g.status = 'ok' order by 1, 2""").fetchall()
    if lim := os.environ.get("RQ3_LIMIT"):
        rows = rows[: int(lim)]
    by_repo: dict[str, list] = {}
    for r in rows:
        by_repo.setdefault(r[0], []).append(r)

    def work(repo: str):
        path = cfg.path("clones") / repo.replace("/", "__")
        prs = [PRBefore(n, _utc(c), set(files or []), set(shas or []) | {ms} - {None})
               for _, n, c, ms, _, shas, files in by_repo[repo]]
        if not path.exists():
            return repo, "no_clone", None, prs, {}
        branch = by_repo[repo][0][4] or "HEAD"
        since = min(p.created_at for p in prs) - timedelta(days=window)
        until = max(p.created_at for p in prs)
        try:
            commits = git_log(str(path), branch, since, until)
            start = repo_start(str(path), branch)
        except subprocess.CalledProcessError as e:
            return repo, "log_failed", _err(e), prs, {}
        counts = count_baseline(commits, prs, window)
        return repo, "ok", None, prs, {
            p.pr_number: (counts[p.pr_number], exposure_days(p.created_at, start, window, floor))
            for p in prs}

    out_rows, failed = [], []
    with ThreadPoolExecutor(max_workers=int(os.environ.get("RQ3_CLONE_WORKERS", 8))) as pool:
        for repo, status, err, prs, counts in tqdm(pool.map(work, by_repo), total=len(by_repo),
                                                    desc="repos"):
            if status != "ok":
                failed.append((repo, status, err))
            for p in prs:
                k, days = counts.get(p.pr_number, (None, None))
                out_rows.append((repo, p.pr_number, k, days,
                                 None if k is None else k / (days / 7)))

    con.execute("""create or replace table pr_baseline(repo_name varchar, pr_number int,
        n_baseline_commits int, exposure_days double, baseline_churn double)""")
    con.executemany("insert into pr_baseline values (?,?,?,?,?)", out_rows)
    for repo, status, err in failed:
        print(f"  {status}: {repo} {err or ''}")
    n = "select count(*), count(distinct repo_name) from pr_baseline"
    for label, k, repos in record_funnel(con, "s7_baseline", [
        ("PRs with gh_pr ok", n),
        ("+ baseline computed (repo log ok)", n + " where baseline_churn is not null"),
        (f"  of which >=1 commit to its files in the {window}d before",
         n + " where n_baseline_commits > 0"),
    ]):
        print(f"  {k:>6} PRs  {repos:>4} repos  {label}")
