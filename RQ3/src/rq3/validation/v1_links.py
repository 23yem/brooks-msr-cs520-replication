"""V1 (#8): does the linked spec describe this PR's change? Gate G4 decides which PRs
enter (Tier A only, or A + B), so the unit is the PR (D15):

  1. draw 100 PRs stratified by link_tier (pr_spec_bundle), from the PRs the model
     uses: named agent (S4) and traceable history (pr_fixes);
  2. for each, pick one of its guidance links (pr_spec_link where is_guidance) by
     seeded hash.

Precision is then a per-PR estimate (weight 1/p_incl), so PRs with many links don't
dominate it and links from one PR aren't treated as independent.
"""
from __future__ import annotations

from rq3.config import Config
from rq3.sampling import _rank, stratified_sample
from rq3.validation import pr_url, save_sample

NAME = "V1"
LABEL_COLUMNS = ["item_id", "label", "note"]   # label: implements | related | unrelated


def draw(cfg: Config, con) -> list[dict]:
    spec = cfg["validation"][NAME]
    # distinct: pr_spec_link has one exact duplicate row (complytime/complyctl#496)
    links = con.execute("""
        select distinct l.repo_name, l.pr_number, b.link_tier, l.file_url_sha16, l.file_path
        from pr_spec_link l
        join pr_spec_bundle b using (repo_name, pr_number)
        join pr_fixes using (repo_name, pr_number)
        join pr_agent a using (repo_name, pr_number)
        where l.is_guidance and a.agent not in ('unknown', 'conflict')""").fetchall()
    by_pr: dict[str, list[tuple[str, str]]] = {}
    tier: dict[str, str] = {}
    for r, n, t, sha, path in links:
        by_pr.setdefault(f"{r}#{n}", []).append((sha, path))
        tier[f"{r}#{n}"] = t
    rows = stratified_sample(tier.items(), spec["n"], cfg["seed"], spec["min_per_stratum"],
                             salt=NAME)
    for row in rows:
        pr = row["item_id"]
        sha, path = min(by_pr[pr], key=lambda x: _rank(cfg["seed"], f"{pr}:{x[0]}", NAME))
        repo, n = pr.rsplit("#", 1)
        row["item_id"] = f"{pr}:{sha}"
        row["url"] = pr_url(repo, int(n)) + "/files"
        row["spec_path"] = path
        row["n_links"] = len(by_pr[pr])
    save_sample(cfg, NAME, rows, LABEL_COLUMNS, spec["annotators"])
    return rows
