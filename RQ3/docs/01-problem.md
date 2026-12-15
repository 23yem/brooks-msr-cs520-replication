# 01 · Problem

## Research question
> When a spec gives an AI coding agent less detail about **how** to build something,
> does the resulting code need more fixes after it merges, and does this differ by agent?

## Constructs and how we measure them

```mermaid
flowchart LR
    subgraph Construct
        C1[How-to-build detail<br/>of the spec]
        C2[Coding agent]
        C3[Post-merge defects<br/>in the PR's code]
    end
    subgraph Measurement
        M1["how_detail ∈ {0,1,2,3}<br/>3 LLMs, majority vote<br/>validated vs 2 humans (α)"]
        M2["agent label<br/>bot login · trailers ·<br/>PR body · branch prefix"]
        M3["fixes_30d<br/>fix-keyword commits whose<br/>changed lines SZZ-blame to the PR"]
    end
    C1 -.operationalized as.-> M1
    C2 -.-> M2
    C3 -.-> M3
```

| Construct | Variable | Validity check |
|---|---|---|
| How-to-build detail | `how_detail` (0–3), rubric in [`annotation/rubric.md`](../annotation/rubric.md) | LLM-human Krippendorff α ≥ 0.67 |
| What-to-build detail (control) | `what_detail` (0–4): acceptance criteria, edge cases, Gherkin/EARS, success criteria | SpecMine's parsed flags |
| Agent | `agent` | Hand check, precision ≥ 0.9 |
| Post-merge defects | `fixes_30d` (also 14d and 90d; same-file variant; reverts) | Hand check, precision ≥ 0.7 |

**Unit of analysis:** one merged PR that changes code and touches ≥1 guidance spec.

## Hypotheses

| | Statement | Status |
|---|---|---|
| **H1** | Lower `how_detail` → higher expected `fixes_30d` (IRR < 1 per level) | Primary |
| **H2** | The `how_detail` slope differs across agents | Primary if ≥2 agents have ≥30 PRs, else exploratory |
| **H3** | Lower `how_detail` → lower merge rate | **Blocked**: SpecMine contains merged PRs only ([D2](decisions.md#d2)) |

## Why the answer isn't obvious
- More detail could *reduce* fixes (fewer wrong guesses by the agent) or *increase*
  them (detailed specs come with harder tasks, and prescriptive specs can be wrong).
- Agents differ in how much they rely on the spec, which is the point of H2.

## Scope
**In:** SpecMine's PR layer (5,979 unique spec-touching PRs, 581 repos, Aug 2025–Jul 2026).
**Out:** the 470k-file spec census without PRs; issue-tracker defects; non-GitHub hosting.

## Main threats (full list in [05](05-analysis-plan.md#threats))

```mermaid
flowchart TD
    T1[Task complexity] -->|more detail written| X[how_detail]
    T1 -->|more fixes needed| Y[fixes_30d]
    T2[Repo practices<br/>tests, review culture] --> X
    T2 --> Y
    T3[Agent choice] --> X
    T3 --> Y
    X -->|H1 effect of interest| Y
    style X fill:#e8eefb,stroke:#2f5fd0
    style Y fill:#e8eefb,stroke:#2f5fd0
```

These are confounders we control for: complexity (task type, PR churn, spec length),
the repo (random intercept, plus within-repo analysis), and the agent (a model term).
The design gives associations, not causal effects, and the paper says so.
