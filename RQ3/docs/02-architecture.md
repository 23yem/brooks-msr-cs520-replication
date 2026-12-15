# 02 · Architecture

## Pipeline at a glance

```mermaid
flowchart LR
    classDef ext fill:#fff4e6,stroke:#d9480f,stroke-dasharray:4 3
    classDef src fill:#e8eefb,stroke:#2f5fd0
    classDef gate fill:#fff9db,stroke:#f08c00
    HF[(Hugging Face<br/>SpecMine Parquet)]:::src
    GH[(GitHub GraphQL<br/>+ git clones)]:::ext
    LLM[(3 local LLM CLIs<br/>subscription usage)]:::ext
    HF --> S0[S0 download<br/>+ profile] --> S1[S1 filter] --> S2[S2 link]
    S2 --> S3[S3 mine]
    GH --> S3
    S3 --> S4[S4 agent ID]
    S3 --> S6[S6 fixes]
    S2 --> S5[S5 score]
    S3 -.spec text at base sha.-> S5
    LLM --> S5
    S4 --> G1{{"gate: PRs/agent"}}:::gate
    S5 --> G2{{"gate: α ≥ 0.67"}}:::gate
    S6 --> G3{{"gate: precision ≥ 0.7"}}:::gate
    G1 --> S7[S7 frame + model]
    G2 --> S7
    G3 --> S7
    S7 --> P[paper]
```

## Process model
Every stage is a Python module with `run(cfg, con)`. They share **one DuckDB file**
(`data/rq3.duckdb`), and the raw Parquet appears in it as views named `raw_*`.

```mermaid
sequenceDiagram
    participant U as make <stage>
    participant CLI as rq3.cli
    participant DB as db.connect()
    participant St as stages.sN.run
    U->>CLI: python -m rq3 link
    CLI->>DB: open data/rq3.duckdb
    DB->>DB: create view raw_<t> over data/raw/<t>.parquet (each table)
    DB->>DB: ensure table funnel exists
    CLI->>St: run(cfg, con)
    St->>DB: create or replace table pr_spec_link / pr_spec_bundle
    St->>DB: record_funnel('s2_link', steps) — deletes + reinserts its rows
    St-->>U: prints the funnel
```

**Idempotency.** Each stage uses `create or replace` on its own tables and rewrites
its own `funnel` rows. Rerunning a stage gives the same result and changes nothing
upstream. Downstream stages must be rerun by hand (the Makefile `all` target runs them in order).

## Data model

```mermaid
erDiagram
    raw_pull_requests ||--o{ raw_pr_files : "repo_name, pr_number"
    raw_pr_files }o--|| raw_spec_files : "repo_name, file_path (is_spec=1)"
    raw_spec_files ||--o| raw_spec_content_features : file_url_sha16
    raw_spec_files ||--o{ raw_spec_links : "file_url_sha16 = spec_url_sha16"

    pr_candidates ||--o{ pr_spec_link : "S2"
    pr_candidates ||--o| pr_spec_bundle : "S2 (guidance specs only)"
    pr_spec_bundle ||--o| gh_pr : "S3"
    gh_pr ||--o{ gh_commit : "S3: commits in PR"
    gh_pr ||--o{ gh_followup_commit : "S3: after merge"
    pr_spec_bundle ||--|| pr_agent : "S4"
    pr_spec_bundle ||--o{ spec_score_raw : "S5: one per model"
    pr_spec_bundle ||--o| spec_score : "S5: aggregated"
    gh_followup_commit ||--o{ fix_commit : "S6"
    pr_spec_bundle ||--o| pr_fixes : "S6"

    pr_candidates {
        varchar repo_name PK
        int pr_number PK
        varchar sdd_tool
        timestamp merged_at
        int additions
        int deletions
    }
    pr_spec_bundle {
        varchar repo_name PK
        int pr_number PK
        int n_guidance_specs
        varchar_list spec_paths
        int spec_words
        varchar link_tier "A | B"
        varchar spec_mode "proposal | archive"
        int what_acceptance
    }
    pr_agent {
        varchar agent "claude | codex | ... | other | unknown | conflict"
        varchar_list sources "e.g. trailer:claude"
    }
    spec_score {
        int score "0-3"
        varchar rule "majority | median"
        double mean
        int spread
    }
    pr_fixes {
        int fixes_14d
        int fixes_30d
        int fixes_90d
        int samefile_fixes_30d
        int reverts_30d
    }
```

`funnel(stage, step, label, n_prs, n_repos)` sits beside all of these and is written by S1 and S2 (and later S4 and S6).

## External calls and caching

```mermaid
flowchart LR
    St[stage] -->|request dict| K["sha256(json(request))"]
    K --> Q{cache file exists?<br/>data/cache/ns/ab/abcd….json}
    Q -- yes --> R[return cached JSON]
    Q -- no --> API[call API<br/>tenacity retry + backoff]
    API --> W[write .tmp then atomic rename]
    W --> R
```

- **GitHub** (`namespace=github`): one GraphQL query per PR, with commits paginated 100 at a time.
  When `rateLimit.remaining < 50`, the miner sleeps until the reset time. A crashed run resumes from the cache.
- **LLMs** (`namespace=llm`): calls go through the local `claude` / `codex` / `vibe` CLIs
  on subscription usage (no API keys), each in an empty temp dir. The key is CLI + model +
  prompt, so only a prompt edit triggers re-scoring. Back this cache up: it represents
  usage quota spent.
- **git**: blobless partial clones (`--filter=blob:none`) under `data/clones/`. They hold full
  history, and file contents are fetched lazily when `git blame` / `git show` needs them.

## Configuration
`config/config.yaml` is the only place for thresholds, windows, gate values, model
IDs, and the sampling seed (`520`). Tests build their own config that points at
synthetic Parquet in a temp dir (`tests/conftest.py`).

## Testing strategy

```mermaid
flowchart TD
    F[tests/conftest.py<br/>hand-written rows → Parquet in tmp] --> T1[test_filter_link<br/>SQL rules + funnel counts]
    P[pure functions] --> T2[test_agent<br/>attribution rules]
    P --> T3[test_fixes_score_sampling<br/>commit classifier · revert matching ·<br/>score aggregation · sampling determinism]
    T1 & T2 & T3 --> CI[GitHub Actions: ruff + pytest]
```

Network code (S3, S5 calls) isn't unit-tested. We check it with `RQ3_LIMIT=5` smoke runs
and with the hand-validation gates.
