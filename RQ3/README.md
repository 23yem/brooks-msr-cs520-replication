# CS520 Final — Spec detail vs. post-merge fixes in agent-written code

**Research question (RQ3).** When a spec gives an AI coding agent less detail about
*how* to build something, does the merged code need more fixes afterwards, and does
that differ by agent?

**Data.** [SpecMine v1.0](https://huggingface.co/datasets/ShyAgarwal/specmine)
(MSR 2027 Mining Challenge; Zenodo DOI `10.5281/zenodo.22102779`), plus our own
GitHub mining for commits, trailers, and post-merge history.

| Hypothesis | Test |
|---|---|
| **H1** Less how-to-build detail → more post-merge fixes | IRR of `how_detail` in a negative-binomial GLMM |
| **H2** The effect differs by agent | LRT on `how_detail × agent` + per-agent slopes |
| **H3** Less detail → lower merge rate | *Blocked*: SpecMine has merged PRs only ([#decision](docs/decisions.md#d2)) |

## Where we are (2026-12-14)

```mermaid
flowchart LR
    classDef done fill:#d8f3dc,stroke:#2d6a4f,color:#1b4332
    classDef wip fill:#fff3bf,stroke:#e67700,color:#663c00
    classDef todo fill:#f1f3f5,stroke:#868e96,color:#343a40
    S0[S0 download + profile]:::done --> S1[S1 filter]:::done --> S2[S2 link]:::done
    S2 --> S3[S3 GitHub mining]:::done --> S4[S4 agent ID]:::done
    S3 --> S6[S6 fix detection]:::done
    S2 --> S5[S5 LLM scoring]:::done
    S4 --> S7[S7 analysis]:::done
    S5 --> S7
    S6 --> S7
    S7 --> P[Course report]:::done
    S7 -.-> V[V1–V5 human validation]:::todo
```

Done = implemented, tested, and run on the real data. Not started = no work yet.

**Reality check.** The pipeline has run end to end, but **no human validation was done**. The
V1–V5 samples are drawn and committed (`annotation/samples/`). The label files in
`annotation/labels/` (`V1_aryaman.csv` … `V5_aryaman.csv`) list the item IDs but hold no labels. Gates G1 and G2 ([04](docs/04-sampling-and-validation.md))
are unchecked, so the results below are **provisional**: we don't yet know the precision of the
links, agent IDs, how-detail scores, or fix detection.

**Provisional result** (full table in [`reports/model_results.md`](reports/model_results.md); n = 1,409 PRs, 241 repos):

- **H1:** IRR for one more how-detail level = 0.946 [0.799, 1.120], p = 0.52. No detectable effect.
- **H2:** how-detail × agent LRT χ²(4) = 2.99, p = 0.56. Every per-agent CI includes 1.
- **Robustness:** R1, R2, R4, R5, R7, and R9 agree. R3, R6, and R10 did not converge. DHARMa flags overdispersion (p = 0.008).
- **Caveats:** 1,218 of 1,409 PRs score how-detail = 3, so there is little low-detail variation. Claude wrote 84% of the PRs. H3 was not tested (#22).

**Not done** (issues closed on 2026-12-06): validation labels (#3, #7, #8, #15) and agreement (#16),
SMD checks (#24), rubric anchors (#13), the spec length cap (#31), the S2 duplicate row (#39), the
forest plot (#20), root-cause annotation (#21), and the MSR paper (#23).

**Funnel** (from [`reports/profile.md`](reports/profile.md)):

```mermaid
flowchart TD
    A["5,979 spec-touching PRs · 581 repos"] -->|merged + changes code| B["4,854 PRs · 535 repos"]
    B -->|touches a spec in spec_files| C["4,848"]
    C -->|"≥1 spec that isn't living/config/removed"| D["4,160"]
    D -->|"≥1 non-stub guidance spec"| E["<b>4,074 PRs · 483 repos</b><br/>(2,827 Tier A · 1,247 Tier B)"]
    E -->|"found on GitHub (S3)"| G["4,060 · 14 missing"]
    G -->|"spec text and PR history recovered (S5, S6)"| H["4,015 · 45 dropped"]
    H -->|"single named agent (S4)"| F["<b>1,409 PRs</b><br/>claude 1,185 · copilot 92 · codex 88 · cursor 30 · other 14<br/>(178 mixed-agent conflicts, 2,428 unknown: excluded)"]
```

`reports/profile.md` lists 2,487 unknown PRs because S4 labels all 4,074. The 59 dropped at the
GitHub and history steps (14 + 45) were all unknown, which leaves 2,428.

## Quickstart

```bash
uv sync --all-extras          # Python 3.12 env (uv installs Python if needed)
cp .env.example .env          # add GITHUB_TOKEN (or rely on `gh auth token`)
make download                 # ~1.6 GB of Parquet into data/raw (gitignored)
make filter link              # seconds
make profile                  # writes reports/profile.md (funnel covers the stages run so far)
make mine agent               # GitHub mining (~30 min for 4k PRs, cached + resumable)
make test                     # synthetic fixtures; no download needed
make disk                     # what this project uses on disk; see CLEANUP.md
```

Smoke-run any GitHub stage on a few PRs with `RQ3_LIMIT=5 make mine`.

## Reproduce Table 4

Table 4 in the report (the RQ3 model results) can be rerun from the committed
[`reports/frame.csv`](reports/frame.csv) (1,409 PRs). You only need R: no SpecMine download,
GitHub token, Python setup, or LLM scoring.

Install the R packages once (tested with R 4.6.2, glmmTMB 1.1.15.2, emmeans 2.0.5,
DHARMa 0.5.1, dplyr 1.2.1):

```bash
Rscript -e 'install.packages(c("glmmTMB", "emmeans", "DHARMa", "dplyr"), repos = "https://cloud.r-project.org")'
```

Then, from this folder (the one with this README), run the models (about 10 seconds on a laptop):

```bash
Rscript --vanilla analysis/model.R reports/frame.csv rerun-rq3
```

It writes two files to `rerun-rq3/`. Compare them with the committed results:

```bash
diff reports/robustness.csv rerun-rq3/robustness.csv        # no output = identical
diff reports/model_results.md rerun-rq3/model_results.md    # only the "Generated by" line differs (input path)
```

`model_results.md` has the H1 IRR, the H2 test, the per-agent IRRs and the DHARMa diagnostics;
`robustness.csv` has every robustness check. The run prints non-convergence warnings for R3, R6
and R10. That is expected: the committed results report those three as not converged too. Other R
or package versions may change the last digits.

The PRs and "Share at level 3" columns of Table 4 come straight from `reports/frame.csv`
(base R, no packages needed):

```bash
Rscript --vanilla -e 'd <- read.csv("reports/frame.csv"); l3 <- d$how_detail == 3; print(data.frame(PRs = c(all = nrow(d), table(d$agent)), level3_pct = round(100 * c(mean(l3), tapply(l3, d$agent, mean)), 1)))'
```

## Repository map

```
config/config.yaml     every threshold, window, model ID, seed (single source of truth)
src/rq3/               pipeline package; one module per stage in src/rq3/stages/
  db.py cache.py       DuckDB access + funnel logging; disk cache for all API calls
  sampling.py          seeded stratified samples with manifests (validation sets)
prompts/               LLM prompts (S5)
annotation/            rubric, labeling guides, sample manifests, human labels (committed)
analysis/model.R       NB GLMM for H1/H2 (S7b)
reports/               small generated reports that are committed (profile, model results, robustness)
tests/                 pytest on synthetic Parquet fixtures
docs/                  design docs (start with 02-architecture.md)
data/                  raw Parquet, DuckDB, caches, clones; never committed
CLEANUP.md             everything this project puts on disk, and how to remove it
```

## Docs

| Doc | What it covers |
|---|---|
| [01 Problem](docs/01-problem.md) | RQ, hypotheses, constructs, scope, threats |
| [02 Architecture](docs/02-architecture.md) | Pipeline, data model (ER), caching, idempotency |
| [03 Stages](docs/03-stages.md) | Each stage's inputs, rules, outputs, with diagrams |
| [04 Sampling & validation](docs/04-sampling-and-validation.md) | What we sample, how, and every go/no-go gate |
| [05 Analysis plan](docs/05-analysis-plan.md) | Frozen model, causal DAG, robustness checks |
| [06 Work plan](docs/06-work-plan.md) | Original two-person plan, timeline, hand-offs, issue map |
| [Decisions](docs/decisions.md) | Every design choice with its reason (D1…) |
| [System design (HTML)](docs/system-design.html) | The original one-page design |
| [AGENTS.md](AGENTS.md) | Rules for humans and AI agents working in this repo |

## Team

RQ3 contributions, as listed in Appendix A of the report:

| Who | Built | Wrote |
|---|---|---|
| **Aryaman Tepal** (@aryamantepal) | RQ3 hypotheses and analysis plan, SpecMine selection (S1), specification linking (S2), three-model detail scoring (S5) | RQ3 methods, related work |
| **Kabir Sharma** (@krizer18) | Agent labeling (S4), SZZ fix detection (S6), negative-binomial models and robustness checks (S7) | RQ3 results, threats to validity, conclusion |

Work is tracked in [GitHub Issues](https://github.com/aryamantepal/CS520-Final/issues)
under four milestones; see [docs/06-work-plan.md](docs/06-work-plan.md).
