"""V3 (#B1): does the S5 how-detail score match a human reading the same spec?
PRs stratified by the S5 majority score with a floor per level (docs/04), so the rare
low levels are checked too. Label blind: the manifest holds no score, only the stratum.

Population: the analysis PRs (one named agent, S4) that S5 scored. The stratum is the
score at draw time; agreement is computed later against whatever S5 holds then.
"""
from __future__ import annotations

from rq3.config import Config
from rq3.sampling import stratified_sample
from rq3.validation import pr_url, save_sample

NAME = "V3"
LABEL_COLUMNS = ["item_id", "score", "evidence_quote", "note"]


def draw(cfg: Config, con) -> list[dict]:
    spec = cfg["validation"][NAME]
    pop = con.execute("""select s.repo_name, s.pr_number, s.score from spec_score s
                         join pr_agent a using (repo_name, pr_number)
                         where a.agent not in ('unknown', 'conflict')
                           and s.score is not null""").fetchall()
    rows = stratified_sample(((f"{r}#{n}", f"llm{score}") for r, n, score in pop), spec["n"],
                             cfg["seed"], spec["min_per_stratum"], salt=NAME)
    for row in rows:
        repo, n = row["item_id"].rsplit("#", 1)
        row["url"] = pr_url(repo, int(n))
    save_sample(cfg, NAME, rows, LABEL_COLUMNS, spec["annotators"])
    return rows
