"""V5 (#7): fix-detection recall. Simple random sample of 50 traceable PRs (pr_fixes) that
the model uses (named agent);
the labeler reads every follow-up commit in the primary window and lists the true
fixes of the PR's code (D15).

Besides the manifest, writes annotation/samples/V5_followups.csv: each sampled PR's
follow-up commits (default-branch commits touching its code files within the window,
from S3) with a link and subject line. S6's verdicts are left out so labeling is blind.
"""
from __future__ import annotations

from rq3.config import Config
from rq3.sampling import simple_random_sample
from rq3.validation import commit_url, manifest_path, pr_url, save_sample, write_once

NAME = "V5"
LABEL_COLUMNS = ["pr_id", "fix_shas", "note"]   # fix_shas: space-separated


def draw(cfg: Config, con) -> list[dict]:
    spec = cfg["validation"][NAME]
    window = int(cfg["fixes"]["primary_window_days"])
    pop = con.execute("""select repo_name, pr_number from pr_fixes
                         join pr_agent a using (repo_name, pr_number)
                         where a.agent not in ('unknown', 'conflict')""").fetchall()
    rows = simple_random_sample([f"{r}#{n}" for r, n in pop], spec["n"], cfg["seed"],
                                salt=NAME)
    picked = [tuple(row["item_id"].rsplit("#", 1)) for row in rows]
    fu = con.execute("""
        select f.repo_name || '#' || f.pr_number, f.repo_name, f.sha, x.days_after_merge,
               split_part(f.message, chr(10), 1)
        from gh_followup_commit f
        join fix_commit x using (repo_name, pr_number, sha)
        join (select unnest(?) as k) s on s.k = f.repo_name || '#' || f.pr_number
        where x.days_after_merge <= ?
        order by 1, 4""", [[f"{r}#{n}" for r, n in picked], window]).fetchall()
    n_fu: dict[str, int] = {}
    for item, *_ in fu:
        n_fu[item] = n_fu.get(item, 0) + 1
    for row, (repo, n) in zip(rows, picked, strict=True):
        row["url"] = pr_url(repo, int(n))
        row["n_followups"] = n_fu.get(row["item_id"], 0)
    save_sample(cfg, NAME, rows, LABEL_COLUMNS, spec["annotators"])
    write_once(manifest_path(cfg, f"{NAME}_followups"),
               [{"item_id": item, "sha": sha, "url": commit_url(repo, sha),
                 "days_after_merge": round(days, 2), "subject": subject}
                for item, repo, sha, days, subject in fu])
    return rows
