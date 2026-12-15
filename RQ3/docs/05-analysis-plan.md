# 05 · Analysis plan (frozen)

> **Status: frozen on 2026-11-07, before any outcome (`fixes_*`) was computed.**
> Any change needs an entry in [decisions.md](decisions.md) saying what changed, why,
> and whether outcomes had been looked at.

## Primary model (H1, H2)

```
fixes_30d ~ how_detail * agent
          + what_detail + log1p(spec_words) + log1p(pr_churn) + n_code_files
          + n_reviews + task_type + complexity + baseline_churn + merge_month
          + (1 | repo_name)
family = negative binomial (glmmTMB nbinom2)
```

| Term | Role | Source |
|---|---|---|
| `how_detail` (0–3, numeric) | exposure | S5 majority |
| `agent` (factor; ref = largest) | moderator | S4 |
| `what_detail` (0–4) | control: requirement detail ≠ implementation detail | S2 |
| `log1p(spec_words)` | control: longer specs score higher by construction | S2 |
| `log1p(pr_churn)`, `n_code_files` | control: bigger PRs have more lines to fix | S1 |
| `n_reviews` | control: review catches bugs before merge | S3 |
| `task_type`, `complexity` | control: hard tasks get detailed specs *and* more fixes | S7 (issue B6) |
| `baseline_churn` | control: files that change often get "fixes" anyway | S6/S7 (issue A9) |
| `merge_month` | control: agent versions improve over time | S1 |
| `(1 \| repo_name)` | repo practices, clustering of SEs | — |

**H1:** IRR = exp(β_how_detail) in the main-effects model, with a 95% CI. A one-sided reading
(IRR < 1) is the hypothesis, and we report the two-sided CI.
**H2:** LRT of the main-effects model vs the interaction model, plus per-agent slopes (`emtrends`).
Confirmatory only if gate G1 passes ([04](04-sampling-and-validation.md#gates-go--no-go)).

## Causal picture

```mermaid
flowchart LR
    classDef exp fill:#e8eefb,stroke:#2f5fd0
    classDef out fill:#d8f3dc,stroke:#2d6a4f
    classDef ctl fill:#f1f3f5,stroke:#868e96
    classDef un fill:#fff5f5,stroke:#c92a2a,stroke-dasharray:4 3
    HD[how_detail]:::exp --> FX[fixes_30d]:::out
    AG[agent]:::exp --> FX
    AG -. moderates .-> HD
    CX[task complexity / type]:::ctl --> HD & FX
    SZ[spec length]:::ctl --> HD
    PR[PR size]:::ctl --> FX
    CX --> PR
    RP[repo practices]:::ctl --> HD & FX & AG
    BC[file baseline churn]:::ctl --> FX
    RV[review rounds]:::ctl --> FX
    DEV[developer skill<br/>unobserved]:::un --> HD & FX & AG
```

The red dashed node is unobserved. The within-repo robustness check (R6) partly
absorbs it, because developers are mostly constant within a repo.

## Robustness suite

| # | Variation | Tests sensitivity to |
|---|---|---|
| R1 | 14-day and 90-day windows | window choice |
| R2 | `samefile_fixes_30d` instead of SZZ | fix-detection method |
| R3 | Tier A links only | link noise |
| R4 | `how_detail_mean` (mean of 3 LLMs) | aggregation rule |
| R5 | `spec_mode = proposal` only | archive PRs |
| R6 | repos with ≥2 agents, repo **fixed** effects | between-repo confounding |
| R7 | `how_detail` as a factor (non-linear) | linearity |
| R8 | zero-inflated NB if DHARMa flags excess zeros | distribution |
| R9 | drop specs truncated at 60k chars | truncation |
| R10 | `reverts_30d` as the outcome (logistic) | severe-defect subset |
| R11 | add living-only PRs (686), scored on the base-commit living spec ([D10](decisions.md#d10)) | guidance-spec definition |

*R11 added on 2026-11-07, before any outcome was computed.*

## Reporting
- The funnel table, from `funnel`, covers every exclusion.
- Descriptives: the `how_detail` distribution by agent, and fixes by `how_detail`.
- A forest plot of IRRs across R1–R10.
- Root-cause table (V6) for the mechanism.

## Threats <a id="threats"></a>

| Threat | Type | Mitigation |
|---|---|---|
| LLM scoring bias | construct | 3 model families (Claude, GPT, Gemini), rubric anchors, quoted evidence, α vs humans |
| "fix" ≠ defect | construct | SZZ + non-defect lexicon + V4/V5 precision and recall |
| Agent misattribution | construct | multi-source votes, conflict exclusion, V2 |
| Task complexity confounding | internal | complexity and task-type controls, PR size, R6 |
| Survivorship (merged only) | internal | stated as a limitation; H3 blocked (D2) |
| Unknown-agent exclusion | external | compare included vs excluded PRs on observables |
| SDD adopters ≠ all developers | external | stated; scope is spec-driven development |
| Short follow-up window | internal | 90-day window available for every PR (R1) |
