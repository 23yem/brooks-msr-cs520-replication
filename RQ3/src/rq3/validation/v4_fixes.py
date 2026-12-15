"""V4 (#7): fix-detection precision. Simple random sample of 100 fix_commit rows that
count toward the primary outcome: SZZ fixes (class 'fix', szz true) within
fixes.primary_window_days of the merge, for PRs the model uses (named agent; D15).
The unit is a (PR, fix commit) pair, because one commit can be counted as a fix of
several PRs.
"""
from __future__ import annotations

from rq3.config import Config
from rq3.sampling import simple_random_sample
from rq3.validation import commit_url, pr_url, save_sample

NAME = "V4"
LABEL_COLUMNS = ["item_id", "is_defect_fix", "fixes_pr_code", "note"]


def draw(cfg: Config, con) -> list[dict]:
    spec = cfg["validation"][NAME]
    window = int(cfg["fixes"]["primary_window_days"])
    pop = con.execute("""select f.repo_name, f.pr_number, f.sha from fix_commit f
                         join pr_agent a using (repo_name, pr_number)
                         where f.class = 'fix' and f.szz and f.days_after_merge <= ?
                           and a.agent not in ('unknown', 'conflict')""",
                      [window]).fetchall()
    rows = simple_random_sample([f"{r}#{n}@{sha}" for r, n, sha in pop], spec["n"],
                                cfg["seed"], salt=NAME)
    for row in rows:
        repo, rest = row["item_id"].rsplit("#", 1)
        n, sha = rest.split("@")
        row["url"] = commit_url(repo, sha)
        row["pr_url"] = pr_url(repo, int(n))
    save_sample(cfg, NAME, rows, LABEL_COLUMNS, spec["annotators"])
    return rows
