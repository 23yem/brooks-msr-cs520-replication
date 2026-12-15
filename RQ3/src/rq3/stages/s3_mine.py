"""S3: mine GitHub for what SpecMine does not carry.

    gh_pr               body, merge commit, review counts, base/head SHAs
    gh_commit           every commit in the PR (message carries Co-Authored-By trailers)
    gh_followup_commit  default-branch commits after merge that touch the PR's files (S6 input)

PR metadata comes from the GraphQL API (one query per PR, cached on disk, so a
crash or a rate-limit stop resumes for free). Follow-up commits come from a
partial clone (`--filter=blob:none`) because history queries per file are far
cheaper locally than over the API.

Env: GITHUB_TOKEN (or `gh auth token`). RQ3_LIMIT=N mines only N PRs (smoke runs).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential
from tqdm import tqdm

from rq3.cache import DiskCache
from rq3.config import Config
from rq3.db import record_funnel

GRAPHQL = "https://api.github.com/graphql"

PR_QUERY = """
query($owner: String!, $name: String!, $number: Int!, $after: String) {
  rateLimit { remaining resetAt }
  repository(owner: $owner, name: $name) {
    defaultBranchRef { name }
    pullRequest(number: $number) {
      body
      baseRefOid
      headRefOid
      mergeCommit { oid }
      author { login __typename }
      reviews(first: 1) { totalCount }
      reviewThreads(first: 1) { totalCount }
      comments(first: 1) { totalCount }
      commits(first: 100, after: $after) {
        pageInfo { hasNextPage endCursor }
        nodes { commit {
          oid message committedDate
          authors(first: 5) { nodes { name email user { login } } }
        } }
      }
    }
  }
}
"""


class RateLimited(Exception):
    pass


def _token() -> str:
    tok = os.environ.get("GITHUB_TOKEN")
    if tok:
        return tok
    return subprocess.run(["gh", "auth", "token"], capture_output=True, text=True,
                          check=True).stdout.strip()


class GitHub:
    def __init__(self, cache: DiskCache):
        self.cache = cache
        self.http = httpx.Client(headers={"Authorization": f"bearer {_token()}"}, timeout=60)

    @retry(retry=retry_if_exception_type((httpx.TransportError, RateLimited)),
           wait=wait_exponential(min=2, max=120), stop=stop_after_attempt(8))
    def _post(self, query: str, variables: dict) -> dict:
        r = self.http.post(GRAPHQL, json={"query": query, "variables": variables})
        if r.status_code in (403, 429, 502):
            raise RateLimited(r.text[:200])
        r.raise_for_status()
        data = r.json()
        rl = (data.get("data") or {}).get("rateLimit") or {}
        if rl.get("remaining", 1000) < 50:  # sleep until the hourly window resets
            reset = time.mktime(time.strptime(rl["resetAt"], "%Y-%m-%dT%H:%M:%SZ"))
            time.sleep(max(0, reset - time.time()) + 5)
        return data

    def pull_request(self, repo: str, number: int) -> dict:
        """Returns {'status': ok|missing|error, 'repo': {...}, 'commits': [...]}"""
        owner, name = repo.split("/", 1)

        def fetch():
            commits, after, first = [], None, None
            while True:
                d = self._post(PR_QUERY, {"owner": owner, "name": name,
                                          "number": number, "after": after})
                repo_node = (d.get("data") or {}).get("repository")
                pr = repo_node and repo_node.get("pullRequest")
                if not pr:
                    return {"status": "missing", "errors": d.get("errors")}
                first = first or {"default_branch": (repo_node.get("defaultBranchRef") or {})
                                  .get("name"), **pr}
                page = pr["commits"]
                commits += [n["commit"] for n in page["nodes"]]
                if not page["pageInfo"]["hasNextPage"]:
                    break
                after = page["pageInfo"]["endCursor"]
            first.pop("commits", None)
            return {"status": "ok", "pr": first, "commits": commits}

        return self.cache.get_or_call({"q": "pr", "repo": repo, "n": number}, fetch)


def mine_prs(cfg: Config, con) -> None:
    gh = GitHub(DiskCache(cfg.path("cache"), "github"))
    prs = con.execute("select repo_name, pr_number from pr_spec_bundle order by 1, 2").fetchall()
    if lim := os.environ.get("RQ3_LIMIT"):
        prs = prs[: int(lim)]

    pr_rows, commit_rows = [], []
    for repo, n in tqdm(prs, desc="PRs"):
        res = gh.pull_request(repo, n)
        if res["status"] != "ok":
            pr_rows.append((repo, n, res["status"], None, None, None, None, None, None, None))
            continue
        p = res["pr"]
        pr_rows.append((repo, n, "ok", p["body"], p["baseRefOid"], p["headRefOid"],
                        (p.get("mergeCommit") or {}).get("oid"), p["default_branch"],
                        p["reviews"]["totalCount"], p["reviewThreads"]["totalCount"]))
        for c in res["commits"]:
            logins = [(a.get("user") or {}).get("login") for a in c["authors"]["nodes"]]
            commit_rows.append((repo, n, c["oid"], c["message"], c["committedDate"],
                                [x for x in logins if x]))

    con.execute("""create or replace table gh_pr(repo_name varchar, pr_number int,
        status varchar, body varchar, base_sha varchar, head_sha varchar, merge_sha varchar,
        default_branch varchar, n_reviews int, n_review_threads int)""")
    con.executemany("insert into gh_pr values (?,?,?,?,?,?,?,?,?,?)", pr_rows)
    con.execute("""create or replace table gh_commit(repo_name varchar, pr_number int,
        sha varchar, message varchar, committed_at varchar, author_logins varchar[])""")
    con.executemany("insert into gh_commit values (?,?,?,?,?,?)", commit_rows)
    for status, k in con.execute("select status, count(*) from gh_pr group by 1").fetchall():
        print(f"  {k:>6} PRs  {status}")


def clone_repo(cfg: Config, repo: str) -> str:
    """Blobless partial clone: full history, file contents fetched lazily on blame.
    Clones into `<dest>.partial` and renames at the end, so an interrupted clone is
    never mistaken for a finished one (a killed run once left corrupt clones)."""
    dest = cfg.path("clones") / repo.replace("/", "__")
    if dest.exists():
        return str(dest)
    tmp = dest.with_name(dest.name + ".partial")
    if tmp.exists():
        shutil.rmtree(tmp)
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "clone", "--filter=blob:none", "--no-checkout", "--quiet",
                    f"https://github.com/{repo}.git", str(tmp)],
                   check=True, capture_output=True, text=True)
    tmp.rename(dest)
    return str(dest)


def _err(e: subprocess.CalledProcessError) -> str:
    return ((e.stderr or "").strip() or str(e))[:500]


REC, FLD = "\x1e", "\x1f"


@dataclass
class LogCommit:
    sha: str
    author: str
    committed_at: datetime
    message: str
    files: list[str]


def git_log(repo_path: str, branch: str, since: datetime, until: datetime) -> list[LogCommit]:
    """Every non-merge commit reachable from `branch` with committer date in
    [since, until], with the files it touched. One call per repo; PRs are matched
    to commits in Python (assign_followups), which avoids huge pathspecs."""
    out = subprocess.run(
        # --no-renames: rename detection needs file contents, which a blobless clone
        # would fetch over the network commit by commit (slow and fragile).
        ["git", "-C", repo_path, "log", branch, "--no-merges", "--no-renames", "--name-only",
         f"--since={since.isoformat()}", f"--until={until.isoformat()}",
         f"--format={REC}%H{FLD}%an{FLD}%cI{FLD}%B{FLD}"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True).stdout
    commits = []
    for rec in out.split(REC)[1:]:
        sha, author, when, msg, files = rec.split(FLD, 4)
        commits.append(LogCommit(sha, author, datetime.fromisoformat(when), msg.strip(),
                                 [f for f in files.strip().splitlines() if f]))
    return commits


@dataclass
class PRWindow:
    pr_number: int
    merged_at: datetime
    code_files: set[str]
    own_shas: set[str]   # the PR's commits + its merge commit


def assign_followups(commits: list[LogCommit], prs: list[PRWindow], window_days: int
                     ) -> list[tuple[int, LogCommit, list[str]]]:
    """(pr_number, commit, touched PR files) for every commit that lands in
    (merged_at, merged_at + window] and touches at least one of the PR's code files.
    The PR's own commits never count as its follow-ups."""
    out = []
    span = timedelta(days=window_days)
    for pr in prs:
        for c in commits:
            if c.sha in pr.own_shas or not (pr.merged_at < c.committed_at <= pr.merged_at + span):
                continue
            touched = sorted(pr.code_files.intersection(c.files))
            if touched:
                out.append((pr.pr_number, c, touched))
    return out


def _utc(ts) -> datetime:
    return ts.replace(tzinfo=UTC) if ts.tzinfo is None else ts


def mine_followups(cfg: Config, con) -> None:
    window = max(cfg["fixes"]["windows_days"])
    rows = con.execute("""
        select g.repo_name, g.pr_number, c.merged_at, g.merge_sha, g.default_branch,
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
        try:
            path = clone_repo(cfg, repo)
        except subprocess.CalledProcessError as e:
            return repo, "clone_failed", _err(e), []
        prs = [PRWindow(n, _utc(m), set(files or []), set(shas or []) | {ms} - {None})
               for _, n, m, ms, _, shas, files in by_repo[repo]]
        branch = by_repo[repo][0][4] or "HEAD"
        since = min(p.merged_at for p in prs)
        until = max(p.merged_at for p in prs) + timedelta(days=window)
        try:
            commits = git_log(path, branch, since, until)
        except subprocess.CalledProcessError as e:
            return repo, "log_failed", _err(e), []
        return repo, "ok", None, assign_followups(commits, prs, window)

    status_rows, fu_rows = [], []
    with ThreadPoolExecutor(max_workers=int(os.environ.get("RQ3_CLONE_WORKERS", 8))) as pool:
        for repo, status, err, found in tqdm(pool.map(work, by_repo), total=len(by_repo),
                                             desc="repos"):
            status_rows.append((repo, status, err))
            fu_rows += [(repo, n, c.sha, c.committed_at, c.author, c.message, touched,
                         len(c.files)) for n, c, touched in found]

    con.execute("create or replace table gh_repo_status(repo_name varchar, status varchar, "
                "error varchar)")
    con.executemany("insert into gh_repo_status values (?,?,?)", status_rows)
    con.execute("""create or replace table gh_followup_commit(repo_name varchar,
        pr_number int, sha varchar, committed_at timestamptz, author varchar, message varchar,
        files varchar[], n_files_total int)""")
    con.executemany("insert into gh_followup_commit values (?,?,?,?,?,?,?,?)", fu_rows)
    n = "select count(distinct (repo_name, pr_number)), count(distinct repo_name) from "
    for label, prs, repos in record_funnel(con, "s3_mine", [
        ("PRs in pr_spec_bundle", n + "pr_spec_bundle"),
        ("+ PR found on GitHub (gh_pr ok)", n + "gh_pr where status = 'ok'"),
        ("+ repo cloned and logged",
         n + "gh_pr join gh_repo_status using (repo_name) "
             "where gh_pr.status = 'ok' and gh_repo_status.status = 'ok'"),
        (f"  of which >=1 follow-up commit within {window}d", n + "gh_followup_commit"),
    ]):
        print(f"  {prs:>6} PRs  {repos:>4} repos  {label}")


def run(cfg: Config, con) -> None:
    mine_prs(cfg, con)
    mine_followups(cfg, con)
