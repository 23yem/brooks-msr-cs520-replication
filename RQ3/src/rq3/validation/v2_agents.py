"""V2 (#3): are the S4 agent labels right? 100 PRs stratified by pr_agent.agent,
unknown and conflict included so recall can be estimated (D15).

Population: pr_agent rows whose PR GitHub still has (gh_pr ok); a 404 can't be checked.
"""
from __future__ import annotations

from rq3.config import Config
from rq3.sampling import stratified_sample
from rq3.validation import pr_url, save_sample

NAME = "V2"
LABEL_COLUMNS = ["item_id", "true_agent", "evidence_url", "note"]


def draw(cfg: Config, con) -> list[dict]:
    spec = cfg["validation"][NAME]
    pop = con.execute("""select a.repo_name, a.pr_number, a.agent from pr_agent a
                         join gh_pr g using (repo_name, pr_number)
                         where g.status = 'ok'""").fetchall()
    rows = stratified_sample(((f"{r}#{n}", agent) for r, n, agent in pop), spec["n"],
                             cfg["seed"], spec["min_per_stratum"], salt=NAME)
    for row in rows:
        repo, n = row["item_id"].rsplit("#", 1)
        row["url"] = pr_url(repo, int(n))
    save_sample(cfg, NAME, rows, LABEL_COLUMNS, spec["annotators"])
    return rows
