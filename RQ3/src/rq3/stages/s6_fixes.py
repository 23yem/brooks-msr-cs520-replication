"""S6: count post-merge fixes attributable to each PR.

    fix_commit  one row per (PR, follow-up commit) with classification + evidence
    pr_fixes    one row per PR: fixes_{14,30,90}d (SZZ), samefile_fixes_30d, reverts_30d

A follow-up commit counts as a fix of PR P when (docs/03-stages.md#s6):
  1. it lands on the default branch within the window after P merged,
  2. its message matches the fix lexicon (is_fix_message) and not the
     non-defect lexicon (refactor, docs, bump, format, ...), and
  3. SZZ: at least one line it deletes or modifies was last written by one of
     P's commits (git blame at the fix's parent).
(1)+(2)+file overlap without (3) is the weaker `samefile` robustness count.
Reverts of P (message "Revert ..." naming P's title/sha/number) are counted apart.
"""
from __future__ import annotations

import os
import re
import subprocess
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

from tqdm import tqdm

from rq3.cache import DiskCache
from rq3.config import Config
from rq3.db import record_funnel

FIX_RE = re.compile(
    r"\b(fix(e[sd])?|bug(fix)?|hotfix|patch(ed)?|repair|resolve[sd]?|correct(s|ed)?|"
    r"regression|broke(n)?|crash(es|ed)?|error|fault|defect|issue|wrong|typo in code)\b",
    re.I,
)
NON_DEFECT_RE = re.compile(
    r"^(docs?|chore|style|refactor|ci|build|test|perf)(\(.+\))?!?:|"
    r"\b(bump|upgrade|dependabot|renovate|format(ting)?|lint|prettier|readme|changelog)\b",
    re.I,
)
REVERT_RE = re.compile(r"^revert\b|this reverts commit [0-9a-f]{7,40}", re.I | re.M)
CONVENTIONAL_FIX_RE = re.compile(r"^fix(\(.+\))?!?:", re.I)


def classify_message(message: str) -> str:
    """-> 'revert' | 'fix' | 'non_defect' | 'other'. Conventional `fix:` always wins
    over the non-defect lexicon (e.g. 'fix: bump timeout' is still a fix)."""
    first = message.strip().splitlines()[0] if message.strip() else ""
    if REVERT_RE.search(message):
        return "revert"
    if CONVENTIONAL_FIX_RE.match(first):
        return "fix"
    if NON_DEFECT_RE.search(first):
        return "non_defect"
    if FIX_RE.search(first):
        return "fix"
    return "other"


def reverts_pr(message: str, pr_number: int, pr_title: str, pr_shas: set[str]) -> bool:
    if not REVERT_RE.search(message):
        return False
    shas = set(re.findall(r"[0-9a-f]{7,40}", message))
    return (any(s.startswith(x) or x.startswith(s) for s in shas for x in pr_shas)
            or f"#{pr_number}" in message
            or (bool(pr_title) and pr_title.lower() in message.lower()))


COMMENT_LINE_RE = re.compile(r"^\s*(#|//|/\*|\*|--|<!--|$)")
HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@")


@dataclass
class Hunk:
    old_path: str
    new_path: str
    start: int            # first changed line in the parent (1-based)
    length: int           # lines removed/changed in the parent; 0 = pure addition
    removed: list[str]


def _git(repo: str, *args: str) -> str:
    # core.commitGraph=false: with blobless clones, lazy fetches intermittently fail with
    # "in the commit graph file but not in the object database" (1/3 of blames in a probe).
    # errors="replace": blame/diff output can contain non-UTF-8 bytes (Latin-1 sources).
    return subprocess.run(["git", "-c", "core.commitGraph=false", "-C", repo, *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          check=True).stdout


def parse_diff(diff: str) -> list[Hunk]:
    """Parse `git diff -U0 -M` output into hunks with parent-side line ranges."""
    hunks: list[Hunk] = []
    old = new = None
    cur: Hunk | None = None
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            old = new = cur = None
        elif line.startswith("--- "):
            old = None if line == "--- /dev/null" else line[6:]   # strip '--- a/'
        elif line.startswith("+++ "):
            new = None if line == "+++ /dev/null" else line[6:]
        elif m := HUNK_RE.match(line):
            start, length = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
            cur = Hunk(old or "", new or "", start, length, [])
            hunks.append(cur)
        elif cur is not None and line.startswith("-") and not line.startswith("---"):
            cur.removed.append(line[1:])
    return hunks


def szz_blamed_commits(repo_path: str, fix_sha: str, files: list[str],
                       since_sha: str | None = None) -> set[str]:
    """Commits that last wrote the lines `fix_sha` deletes or changes, limited to
    `files` (paths as of the fix). Whitespace-only changes vanish under -w; hunks
    whose removed lines are all comments/blank are skipped; pure additions have no
    parent lines and are skipped (standard SZZ limitation).

    since_sha: blame only over `since_sha..fix^`. Lines older than since_sha are
    attributed to the boundary and never to a PR commit, so passing the PR's base
    gives the same answer while skipping (and not downloading) older history."""
    wanted = set(files)
    diff = _git(repo_path, "diff", "-U0", "-w", "-M", "--no-color",
                "--src-prefix=a/", "--dst-prefix=b/", "--no-ext-diff", f"{fix_sha}^", fix_sha)
    by_path: dict[str, list[tuple[int, int]]] = {}
    for h in parse_diff(diff):
        if h.new_path not in wanted or not h.old_path or h.length == 0:
            continue
        if all(COMMENT_LINE_RE.match(r) for r in h.removed):
            continue
        by_path.setdefault(h.old_path, []).append((h.start, h.start + h.length - 1))

    blamed: set[str] = set()
    for path, ranges in by_path.items():
        args = ["blame", "--porcelain", "-w"]
        for a, b in ranges:
            args += ["-L", f"{a},{b}"]
        rev = f"{since_sha}..{fix_sha}^" if since_sha else f"{fix_sha}^"
        out = _git(repo_path, *args, rev, "--", path)
        blamed |= _porcelain_commits(out)
    return blamed


def _porcelain_commits(out: str) -> set[str]:
    """Commit shas in `git blame --porcelain` output, excluding range boundaries."""
    commits, boundary, cur = set(), set(), None
    for ln in out.splitlines():
        if re.match(r"^[0-9a-f]{40} \d+ \d+", ln):
            cur = ln.split(" ", 1)[0]
            commits.add(cur)
        elif ln == "boundary" and cur:
            boundary.add(cur)
    return commits - boundary


def szz_blames_pr(repo_path: str, fix_sha: str, files: list[str], pr_shas: set[str]) -> bool:
    """True if any line the fix deletes/changes was last written by a PR commit."""
    return bool(szz_blamed_commits(repo_path, fix_sha, files) & set(pr_shas))


@dataclass
class FollowUp:
    """One (PR, follow-up commit) pair after classification."""
    sha: str
    days: float               # days after the PR merged
    cls: str                  # classify_message(): fix | non_defect | revert | other
    szz: bool | None          # SZZ blames a PR commit; None = SZZ errored or not run
    szz_via_merge_only: bool  # blamed only through the squash/merge commit
    is_revert: bool           # reverts this PR specifically


def summarize_pr(rows: list[FollowUp], windows: list[int], primary: int) -> dict:
    """Per-PR outcome counts. Each count is of distinct commits."""
    out = {f"fixes_{w}d": len({r.sha for r in rows if r.cls == "fix" and r.szz and r.days <= w})
           for w in windows}
    out[f"samefile_fixes_{primary}d"] = len(
        {r.sha for r in rows if r.cls == "fix" and r.days <= primary})
    out[f"reverts_{primary}d"] = len({r.sha for r in rows if r.is_revert and r.days <= primary})
    out["n_followups"] = len({r.sha for r in rows})
    out["szz_errors"] = len({r.sha for r in rows if r.cls == "fix" and r.szz is None})
    return out


def _szz_repo(cfg: Config, repo: str, items: dict[str, tuple[list[str], str | None]]
              ) -> dict[str, set[str] | None]:
    """SZZ for every fix commit in one repo. Successes are cached; errors aren't, so a
    rerun retries them (they're usually network blips during lazy blob fetches)."""
    cache = DiskCache(cfg.path("cache"), "szz")
    path = str(cfg.path("clones") / repo.replace("/", "__"))
    out: dict[str, set[str] | None] = {}
    for sha, (files, since) in items.items():
        key = {"q": "szz", "repo": repo, "sha": sha, "files": sorted(files), "since": since}
        hit = cache.get(key)
        if hit is None:
            try:
                hit = sorted(szz_blamed_commits(path, sha, files, since_sha=since))
                cache.put(key, hit)
            except (subprocess.CalledProcessError, OSError, ValueError):
                out[sha] = None  # one bad commit must not kill the run; counted as szz_errors
                continue
        out[sha] = set(hit)
    return out


def run(cfg: Config, con) -> None:
    windows = [int(w) for w in cfg["fixes"]["windows_days"]]
    primary = int(cfg["fixes"]["primary_window_days"])
    max_w = max(windows)

    prs = {(r, n): {"title": t or "", "base": b, "merge": m, "shas": set(s or [])}
           for r, n, t, b, m, s in con.execute("""
        select b.repo_name, b.pr_number, c.title, g.base_sha, g.merge_sha,
               (select list(sha) from gh_commit k
                 where k.repo_name = b.repo_name and k.pr_number = b.pr_number)
        from pr_spec_bundle b join pr_candidates c using (repo_name, pr_number)
        join gh_pr g using (repo_name, pr_number) where g.status = 'ok'""").fetchall()}
    # D12: PRs whose commits GitHub no longer has can't be traced
    traceable = {k: v for k, v in prs.items() if v["shas"] or v["merge"]}

    rows = con.execute(f"""
        select f.repo_name, f.pr_number, f.sha, f.message, f.files,
               (epoch(f.committed_at) - epoch(c.merged_at)) / 86400.0 as days, c.merged_at
        from gh_followup_commit f join pr_candidates c using (repo_name, pr_number)
        where (epoch(f.committed_at) - epoch(c.merged_at)) / 86400.0 <= {max_w}""").fetchall()
    rows = [r for r in rows if (r[0], r[1]) in traceable]
    if lim := os.environ.get("RQ3_LIMIT"):
        keep = sorted(traceable)[: int(lim)]
        traceable = {k: traceable[k] for k in keep}
        rows = [r for r in rows if (r[0], r[1]) in traceable]

    cls = {(r[0], r[2]): classify_message(r[3]) for r in rows}
    # One SZZ per fix commit: union of files over its PRs; blame since the base of the
    # earliest-merged PR it follows (older lines can't belong to any of them).
    work: dict[str, dict[str, tuple[list[str], str | None]]] = defaultdict(dict)
    earliest: dict[tuple[str, str], tuple] = {}
    for repo, n, sha, _, files, _, merged in rows:
        if cls[(repo, sha)] != "fix":
            continue
        cur = work[repo].get(sha, ([], None))
        k = (repo, sha)
        if k not in earliest or merged < earliest[k][0]:
            earliest[k] = (merged, traceable[(repo, n)]["base"])
        work[repo][sha] = (sorted(set(cur[0]) | set(files)), earliest[k][1])

    blamed: dict[tuple[str, str], set[str] | None] = {}
    workers = int(os.environ.get("RQ3_SZZ_WORKERS", 12))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(_szz_repo, cfg, repo, items): repo for repo, items in work.items()}
        for fut in tqdm(as_completed(futs), total=len(futs), desc="repos (SZZ)"):
            repo = futs[fut]
            for sha, b in fut.result().items():
                blamed[(repo, sha)] = b

    per_pr: dict[tuple[str, int], list[FollowUp]] = defaultdict(list)
    fc_rows = []
    for repo, n, sha, msg, files, days, _ in rows:
        pr = traceable[(repo, n)]
        c = cls[(repo, sha)]
        b = blamed.get((repo, sha))
        own, merge = pr["shas"], ({pr["merge"]} if pr["merge"] else set())
        szz = None if (c == "fix" and b is None) else bool(b and b & (own | merge))
        via_merge = bool(b and (b & merge) and not (b & own))
        rev = c == "revert" and reverts_pr(msg, n, pr["title"], own | merge)
        fu = FollowUp(sha, days, c, szz if c == "fix" else False, via_merge, rev)
        per_pr[(repo, n)].append(fu)
        fc_rows.append((repo, n, sha, days, c, files, fu.szz, via_merge, rev))

    con.execute("""create or replace table fix_commit(repo_name varchar, pr_number int,
        sha varchar, days_after_merge double, class varchar, files varchar[], szz boolean,
        szz_via_merge_only boolean, reverts_pr boolean)""")
    con.executemany("insert into fix_commit values (?,?,?,?,?,?,?,?,?)", fc_rows)

    cols = ([f"fixes_{w}d" for w in windows]
            + [f"samefile_fixes_{primary}d", f"reverts_{primary}d", "n_followups", "szz_errors"])
    pf_rows = [(r, n, *summarize_pr(per_pr.get((r, n), []), windows, primary).values())
               for (r, n) in sorted(traceable)]
    con.execute("create or replace table pr_fixes(repo_name varchar, pr_number int, "
                + ", ".join(f"{c} int" for c in cols) + ")")
    con.executemany(f"insert into pr_fixes values ({','.join(['?'] * (len(cols) + 2))})",
                    pf_rows)

    n = "select count(*), count(distinct repo_name) from "
    for label, k, repos in record_funnel(con, "s6_fixes", [
        ("PRs with gh_pr ok", f"select {len(prs)}, {len({r for r, _ in prs})}"),
        ("+ PR history available (D12)", n + "pr_fixes"),
        (f"  of which >=1 follow-up commit within {max_w}d", n + "pr_fixes where n_followups > 0"),
        (f"  of which >=1 same-file fix within {primary}d",
         n + f"pr_fixes where samefile_fixes_{primary}d > 0"),
        (f"  of which >=1 SZZ fix within {primary}d", n + f"pr_fixes where fixes_{primary}d > 0"),
        (f"  of which >=1 revert within {primary}d", n + f"pr_fixes where reverts_{primary}d > 0"),
        ("  of which >=1 SZZ error (rerun to retry)", n + "pr_fixes where szz_errors > 0"),
    ]):
        print(f"  {k:>6} PRs  {repos:>4} repos  {label}")
