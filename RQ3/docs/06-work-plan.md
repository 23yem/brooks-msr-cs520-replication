# 06 · Work plan

> This is the original plan. The final split was different: see
> [Team](../README.md#team) in the README for who did what.

Two tracks that run in parallel and meet at S7. **Track A** owns the data (what each
PR is, who wrote it, what broke after it). **Track B** owns the measurement and the
inference (how detailed the spec was, and what the model says).

| | Track A: data & mining | Track B: measurement & analysis |
|---|---|---|
| Owner | @aryamantepal | @krizer18 |
| Stages | S0–S4, S6, spec text loader | S5, S7, paper |
| Validation sets | V1 links, V2 agents, V4/V5 fixes | V3 detail (both annotate), V6 root cause |
| Hand-offs out | `pr_spec_bundle`, `pr_agent`, `pr_fixes`, spec text | `spec_score`, `frame.parquet` results |

## Dependency graph (issue numbers)

```mermaid
flowchart LR
    classDef a fill:#e8eefb,stroke:#2f5fd0
    classDef b fill:#fff4e6,stroke:#d9480f
    classDef gate fill:#fff9db,stroke:#f08c00
    A2["#2 full PR mining"]:::a --> A4{{"#4 gate G1<br/>PRs per agent"}}:::gate
    A11["#11 claude/ drop-out"]:::a --> A4
    A2 --> A3["#3 V2 agent check"]:::a
    A2 --> A1["#1 follow-up commits"]:::a
    A1 --> A5["#5 SZZ"]:::a --> A6["#6 S6 pipeline"]:::a --> A7["#7 V4/V5 fix check"]:::a
    A1 --> A9["#9 baseline churn"]:::a
    A1 --> A10["#10 spec text loader"]:::a
    A8["#8 V1 link check"]:::a
    B1["#13 rubric calibration"]:::b --> B3{{"#15 V3 human α"}}:::gate
    B2["#14 LLM runner"]:::b --> B4["#16 agreement report"]:::b
    A10 --> B5["#17 full scoring"]:::b
    B3 --> B4 --> B5
    B12["#24 SMD balance"]:::b
    B6["#18 task/complexity controls"]:::b --> B7["#19 model.R"]:::b
    A6 --> B7
    B5 --> B7
    A9 --> B7
    B7 --> B8["#20 robustness"]:::b --> B11["#23 paper"]:::b
    A7 --> B9["#21 V6 root cause"]:::b --> B11
    B10["#22 H3 decision"]:::b
    A12["#12 included vs excluded"]:::a --> B11
```

## Timeline
These dates are relative, with week 1 starting Mon 2026-11-09. Shift them to the submission deadline.

```mermaid
gantt
    dateFormat YYYY-MM-DD
    axisFormat %b %d
    section M1 Feasibility
    #2 full PR mining            :a2, 2026-11-09, 3d
    #11 claude/ drop-out         :a11, 2026-11-09, 2d
    #4 gate G1                   :milestone, g1, after a2, 0d
    #22 H3 decision              :b10, 2026-11-09, 2d
    #13 rubric calibration       :b1, 2026-11-09, 5d
    #14 LLM runner               :b2, 2026-11-10, 4d
    section M2 Measurement
    #1 follow-up commits         :a1, after a2, 4d
    #10 spec text loader         :a10, after a1, 2d
    #8 V1 link check             :a8, 2026-11-12, 3d
    #3 V2 agent check            :a3, after a2, 3d
    #15 V3 human alpha           :b3, after b1, 5d
    #16 agreement report         :b4, after b3, 2d
    #24 SMD balance              :b12, after b3, 1d
    section M3 Full data
    #5 SZZ                       :a5, after a1, 4d
    #6 S6 pipeline               :a6, after a5, 3d
    #7 V4/V5 fix check           :a7, after a6, 3d
    #9 baseline churn            :a9, after a1, 3d
    #17 full scoring             :b5, after b4, 2d
    #18 controls                 :b6, 2026-11-16, 5d
    section M4 Analysis + paper
    #19 model.R                  :b7, after a7, 3d
    #20 robustness               :b8, after b7, 3d
    #21 V6 root cause            :b9, after a7, 4d
    #12 included vs excluded     :a12, after a6, 2d
    #23 paper                    :b11, 2026-11-30, 7d
```

## Issue map

| # | Track | Stage | Title | Milestone |
|---|---|---|---|---|
| 1 | A | S3 | Mine post-merge follow-up commits from partial clones | M3 |
| 2 | A | S3 | Full PR mining run + coverage report | M1 |
| 3 | A | S4 | V2: hand-check 100 agent attributions | M2 |
| 4 | A | S4 | Gate G1: PRs per agent after trailers | M1 |
| 5 | A | S6 | Implement SZZ line blame | M3 |
| 6 | A | S6 | S6 pipeline: fix_commit + pr_fixes | M3 |
| 7 | A | S6 | V4/V5: fix-detection precision and recall | M2 |
| 8 | A | S2 | V1: hand-check 100 spec→PR links | M2 |
| 9 | A | S7 | baseline_churn control | M3 |
| 10 | A | S5 | Spec text loader (as the agent saw it) | M2 |
| 11 | A | S2/S4 | Why do `claude/` PRs drop out at S2? | M1 |
| 12 | A | S7 | Included vs excluded PRs comparison | M4 |
| 13 | B | S5 | Rubric calibration with real anchors | M2 |
| 14 | B | S5 | LLM runner for 3 providers | M2 |
| 15 | B | S5 | V3: human how-detail labels + α | M2 |
| 16 | B | S5 | Agreement report | M2 |
| 17 | B | S5 | Full scoring run + cost estimate | M3 |
| 18 | B | S7 | task_type + complexity controls | M3 |
| 19 | B | S7 | Finalize model.R (H1/H2 + diagnostics) | M4 |
| 20 | B | S7 | Robustness suite R1–R10 + forest plot | M4 |
| 21 | B | V6 | Root-cause annotation of confirmed fixes | M4 |
| 22 | B | H3 | Decide: mine unmerged PRs or drop H3 | M1 |
| 23 | B | paper | 4-page MSR paper skeleton | M4 |
| 24 | B | S5 | Balance (SMD) checks for validation samples | M2 |

## Working agreement
- **Hand-off contract = tables.** Track B never waits on Track A's code, only on a table
  (named in [02](02-architecture.md#data-model)). While waiting, build against the
  synthetic fixtures.
- **Both** annotate V3, since it needs two annotators. Neither annotator sees LLM scores.
- **Weekly sync:** update the README status diagram and `reports/profile.md` funnel.
