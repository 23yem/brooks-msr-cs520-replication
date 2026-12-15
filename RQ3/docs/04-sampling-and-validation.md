# 04 · Sampling and validation

## Short answers to the questions we kept asking

| Question | Answer |
|---|---|
| *How are we sampling the Parquet files?* | We don't. Parquet files are storage chunks, not a sample of anything. We load **every** table and analyze **every** PR that passes the funnel (4,074 so far). |
| *Does random sampling imply standard deviation?* | No. **SD** is the spread of the data and exists for any dataset. **Standard error / CI** is our uncertainty about an estimate. Random sampling makes that CI *valid* (unbiased). PRs cluster within repos, so CIs come from the `(1|repo)` model term or a cluster bootstrap. |
| *Did we pick the most random sample?* | There's no "most random" sample. A sample is representative because of the procedure (seeded probability sampling), never because we chose a draw. We check representativeness with standardized mean differences (SMD < 0.1). |
| *Which PRs do we select?* | The S1→S2→S4 funnel in [03](03-stages.md), logged step by step in the `funnel` table. |
| *How do we tie a bug to the spec vs the agent?* | Per PR, we can't, and we say so. The fix is tied to the PR by SZZ line blame. The spec's role vs the agent's comes from the regression across thousands of PRs: the `how_detail` main effect, the `agent` term, and their interaction, plus a qualitative root-cause set. |

## Population vs samples

```mermaid
flowchart TD
    POP["Population: every PR in pr_spec_bundle with an attributed agent<br/>→ analyzed in full, no sampling"]
    POP --> V1["V1 link check<br/>100 links · strata = tier A/B"]
    POP --> V2["V2 agent check<br/>100 PRs · strata = agent label"]
    POP --> V3["V3 detail check<br/>40–60 spec bundles · strata = LLM score 0–3"]
    POP --> V4["V4 fix precision<br/>100 flagged fix commits · SRS"]
    POP --> V5["V5 fix recall<br/>50 PRs fully hand-read · SRS"]
    POP --> V6["V6 root cause<br/>~60 confirmed fixes · strata = how_detail"]
    style POP fill:#e8eefb,stroke:#2f5fd0
```

| Set | Size | Drawn with | Labels | Metric → gate | Owner |
|---|---|---|---|---|---|
| V1 links | 100 | `stratified_sample`, by tier | does the spec describe this PR's change? | precision ≥ 0.85 | A |
| V2 agents | 100 | stratified by `agent` (incl. unknown) | true agent from the PR page | precision ≥ 0.9; recall reported | A |
| V3 detail | 40–60 | stratified by LLM score, floor 8 per level | 0–3 per rubric, 2 annotators blind to LLM | α(humans), α(LLM vs human) ≥ 0.67 | B |
| V4 fixes | 100 | SRS of `fix_commit` | is this a defect fix of the PR's code? | precision ≥ 0.7 | A |
| V5 recall | 50 | SRS of PRs | every follow-up commit read by hand | recall reported | A |
| V6 root cause | ~60 | stratified by `how_detail` | spec gap / agent error / env change / other | descriptive | B |

## The sampling procedure (`src/rq3/sampling.py`)

```mermaid
flowchart LR
    I["items: (id, stratum)"] --> A["allocate: proportional,<br/>floor min_per_stratum<br/>(oversample rare strata)"]
    A --> O["order within stratum by<br/>sha256(seed:id)"]
    O --> T[take first k]
    T --> M["manifest CSV<br/>id · stratum · p_incl · seed"]
    M --> G[(git commit<br/>before labeling)]
```

- **Exact size:** `allocate` gives each stratum its floor (capped at its size), then splits the
  rest proportionally by largest remainder, so a sample has exactly `n` items ([D15](decisions.md#d15)).
  Sizes and floors live in `config.yaml` under `validation`.
- **Drawing:** `make draw SET=V2` writes `annotation/samples/V2.csv` (with a clickable URL per row)
  and a blank `annotation/labels/V2_<annotator>.csv`. It refuses to overwrite a manifest with a
  different draw and never touches an existing label file.
- **Independent sets:** each set salts the hash with its name (`sha256(seed:V2:id)`), so two
  sets over the same ids don't pick the same items ([D15](decisions.md#d15)).
- **Deterministic:** the same seed (`520`) gives the same sample on any machine, and adding
  population rows never reshuffles earlier picks (hash order, not RNG state).
- **Reweighting:** oversampled strata get weight `1 / p_incl` when we estimate population-level precision.
- **Balance check:** `standardized_mean_difference(sample, population) < 0.1` on spec
  words, PR churn, and repo PR count. If it fails, report it. Don't redraw.

## Annotation protocol

```mermaid
sequenceDiagram
    participant S as sampling.py
    participant G as git
    participant A1 as Annotator 1
    participant A2 as Annotator 2
    participant K as agreement script
    S->>G: commit annotation/samples/V3.csv
    par blind, independent
        A1->>G: annotation/labels/V3_a1.csv
    and
        A2->>G: annotation/labels/V3_a2.csv
    end
    G->>K: α(A1, A2)
    K-->>A1: disagreements list
    A1->>A2: adjudicate → V3_gold.csv
    K->>K: α(gold, LLM majority) and per-model α
```

Calibration happens before the measured set: both annotators label 10 extra specs
(not in V3), discuss, and refine the rubric's anchor examples. Calibration labels are
never part of α.

## Gates (go / no-go)

```mermaid
flowchart TD
    G1{"V2: ≥2 agents with ≥30 PRs<br/>and precision ≥ 0.9?"} -->|yes| H2a[H2 confirmatory]
    G1 -->|no| H2b[H2 exploratory: report per-agent descriptives]
    G2{"V3: α ≥ 0.67?"} -->|yes| S5ok[use LLM majority]
    G2 -->|no| S5fix["revise rubric/prompt once on calibration data;<br/>still no → collapse to 3 levels and say so"]
    G3{"V4: precision ≥ 0.7?"} -->|yes| S6ok[SZZ count is primary]
    G3 -->|no| S6fix["tighten lexicon / add LLM fix classifier;<br/>re-measure on a fresh sample"]
    G4{"V1: precision ≥ 0.85?"} -->|yes| ok1[all tiers]
    G4 -->|no| tA[primary = Tier A only]
```
