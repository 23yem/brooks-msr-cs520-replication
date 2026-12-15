# annotation/

Human labels that the paper's validity rests on. Everything here is committed.

```
annotation/
  rubric.md                 how-detail rubric (V3)
  samples/V<k>.csv          drawn by rq3.sampling and committed BEFORE labeling
  labels/V<k>_<who>.csv     one file per annotator, never edited by the other
  labels/V<k>_gold.csv      adjudicated labels
```

Draw a set with `make draw SET=V<k>` (`src/rq3/validation/`). It writes the manifest
(`item_id, stratum, p_incl, seed`, plus a `url` to click through) and a blank label file
per annotator, with item ids pre-filled in seeded random order.

| Set | `item_id` format |
|---|---|
| V1 | `owner/repo#pr:<spec file_url_sha16>`: one link per sampled PR (manifest also has `spec_path`, `n_links`) |
| V2 | `owner/repo#pr` |
| V4 | `owner/repo#pr@<fix sha>` (manifest has the commit `url` and the `pr_url`) |
| V5 | `owner/repo#pr`; the commits to read are in `samples/V5_followups.csv` |

## Label file formats

| Set | Columns |
|---|---|
| V1 links | `item_id, label {implements, related, unrelated}, note` |
| V2 agents | `item_id, true_agent, evidence_url, note` |
| V3 detail | `item_id, score {0..3}, evidence_quote, note` |
| V4 fixes | `item_id, is_defect_fix {0,1}, fixes_pr_code {0,1}, note` |
| V5 recall | `pr_id, fix_shas (space-separated), note` |
| V6 root cause | `item_id, cause {spec_gap, spec_wrong, agent_error, env_change, other}, note` |

## Root-cause codebook (V6)

```mermaid
flowchart TD
    F[confirmed fix of PR code] --> Q1{"Did the spec say anything<br/>about the broken behavior?"}
    Q1 -->|no| G[spec_gap: the agent guessed, wrong]
    Q1 -->|yes| Q2{"Did the code follow the spec?"}
    Q2 -->|yes| W[spec_wrong: the spec prescribed the bug]
    Q2 -->|no| A[agent_error: the spec was clear, the code diverged]
    F --> Q3{"Caused by a later change elsewhere?<br/>dependency bump, API change"} -->|yes| E[env_change]
```

## Rules
- Label blind: hide LLM scores and agent labels when you label V3.
- Don't edit another annotator's file. Disagreements go through adjudication into `_gold`.
- If the sample is missing an item (repo deleted), mark `note=unavailable`. Don't replace it.
