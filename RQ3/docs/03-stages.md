# 03 · Stages

Each section lists: **reads → writes**, the rules, a diagram, status, and open issues.
Numbers are from the real data on 2026-11-07.

---

## S0 · Download and profile
`src/rq3/stages/s0_download.py`, `s0_profile.py` · **HF API → `data/raw/*.parquet`, `reports/profile.md`** · ✅ done

- The download compares each local file's size with the Hugging Face tree API and skips files that already match.
- The profile writes table row counts, the PR layer by SDD tool, the agent coverage
  available from metadata alone, and the funnel so far.

---

## S1 · Filter <a id="s1"></a>
`s1_filter.py` · **`raw_pull_requests` → `pr_candidates`** · ✅ done

```mermaid
flowchart TD
    A["raw_pull_requests<br/>5,992 rows"] -->|"dedupe (repo, pr): same PR under 2 SDD tools"| B["5,979 PRs · 581 repos"]
    B -->|is_merged = 1| C["5,979 (all of them: see D2)"]
    C -->|touches_code = 1| D["4,854 · 535 repos"]
    D -->|"merged_at ≤ mining_date − 90d"| E["4,854 = pr_candidates"]
```

The follow-up window is measured against **our mining date**, not the SpecMine
snapshot, because we mine follow-up commits ourselves ([D1](decisions.md#d1)). Every
PR merged by 2026-07-14, so every PR gets a full 90-day window.

---

## S2 · Spec ↔ PR link <a id="s2"></a>
`s2_link.py` · **`pr_candidates`, `raw_pr_files`, `raw_spec_files`, `raw_spec_content_features`, `raw_spec_links` → `pr_spec_link`, `pr_spec_bundle`** · ✅ done

```mermaid
flowchart LR
    PR[pr_candidates] --> PF["raw_pr_files<br/>is_spec = 1"]
    PF -->|"(repo, file_path)"| SF["spec_file_dedup<br/>1 row per (repo, path)"]
    SF --> F[spec_content_features]
    SF --> L["spec_links<br/>rel='pr' '#N' · branch header"]
    F & L --> LINK["pr_spec_link<br/>1 row per PR × spec"]
    LINK -->|"is_guidance only, group by PR"| B["pr_spec_bundle<br/>1 row per PR"]
```

**Which spec files count as guidance** ([D3](decisions.md#d3)):

```mermaid
flowchart TD
    s[spec file touched by the PR] --> r{spec_role}
    r -->|living| x1[✗ merged summary written after the fact]
    r -->|config| x2[✗ template / tool config]
    r -->|"feature · change_proposal · archived · na"| c{change_status}
    c -->|removed| x3[✗]
    c -->|"added · modified · renamed"| st{"stub?<br/>is_tiny · unfilled placeholder · lorem"}
    st -->|yes| x4[✗]
    st -->|no| ok[✓ guidance spec]
```

**Link tiers** ([D4](decisions.md#d4)):

| Tier | Rule | PRs |
|---|---|---|
| A | co-change **and** an explicit reference: a `spec_links` `pr` ref `#N` = this PR, or the spec's `Feature Branch:` header = the PR head branch | 2,827 |
| B | co-change only (the PR edits the spec and changes code) | 1,247 |

**spec_mode** ([D5](decisions.md#d5)): `proposal` (2,162) if the PR adds or modifies a
feature/change-proposal spec, else `archive` (an OpenSpec archive move that also carries code).

```mermaid
flowchart TD
    A["4,854 candidates"] --> B["4,848 touch a spec in spec_files"]
    B --> C["4,160 touch a non-living, non-config, not-removed spec"]
    C --> D["<b>4,074 have ≥1 non-stub guidance spec · 483 repos</b>"]
```

**Open:** precision check on 100 links (#8).
**Resolved (#11):** 686 candidate PRs (126 repos) touch *only* living specs and drop at
the third step. That includes 104 of the 114 Claude-branch PRs from a single repo. They
stay excluded, and R11 adds them back ([D10](decisions.md#d10)).

---

## S3 · GitHub mining <a id="s3"></a>
`s3_mine.py` · **`pr_spec_bundle` + GitHub → `gh_pr`, `gh_commit`, `gh_repo_status`, `gh_followup_commit`** · 🟡 PR mining full run in progress (#2); follow-ups implemented (#1), first full run pending

```mermaid
sequenceDiagram
    participant M as s3_mine
    participant C as DiskCache(github)
    participant G as GitHub GraphQL
    participant Git as git (partial clone)
    loop each PR in pr_spec_bundle
        M->>C: get {q: pr, repo, n}
        alt cached
            C-->>M: JSON
        else miss
            M->>G: PR_QUERY(owner, name, number, after)
            G-->>M: body, base/head/merge sha, reviews, commits[100]
            Note over M,G: paginate commits; sleep when rateLimit.remaining < 50
            M->>C: put
        end
    end
    M->>M: write gh_pr, gh_commit
    par 8 repos at a time (RQ3_CLONE_WORKERS)
        M->>Git: clone --filter=blob:none --no-checkout (skipped if present)
        M->>Git: ONE git log <default_branch> --no-merges --name-only<br/>since min(merged_at) until max(merged_at)+90d
        Git-->>M: commits + touched files
        M->>M: assign_followups(): per PR, window (merged, merged+90d],<br/>overlap with PR code files, drop PR's own + merge sha
    end
    M->>M: gh_repo_status, gh_followup_commit, funnel('s3_mine')
```

Follow-ups use one `git log` per repo over the union of its PR windows, then match
commits to PRs in Python, which avoids pathspecs with thousands of files. Known limit:
a file renamed after the merge stops matching, because we compare paths as of the PR.
`git log` runs with `--no-renames`. Rename detection needs file contents, which a
blobless clone fetches over the network commit by commit; that made 21 repos (1,007 PRs) fail.
Clones are written to `<name>.partial` and renamed when complete, so an interrupted run
never leaves a half-cloned repo that looks finished.

**Full run (2026-11-08):** 4,060 PRs (479 repos) cloned and logged; **3,798 PRs (433 repos)
have ≥1 follow-up commit within 90 days** that touches their code files. Clones take 9.7 GB.

Smoke run (5 PRs): 60 commits, 19 with `Co-Authored-By` trailers
(`Claude Sonnet 4.5 <noreply@anthropic.com>`).

---

## S4 · Agent attribution <a id="s4"></a>
`s4_agent.py` · **`pr_spec_bundle`, `pr_candidates`, `gh_pr`, `gh_commit` → `pr_agent`** · 🟡 rules done; validation open

```mermaid
flowchart TD
    subgraph Evidence["Evidence sources (each can vote)"]
        L["bot login<br/>copilot-swe-agent[bot]"]
        T["commit trailer<br/>Co-Authored-By: Claude"]
        Bd["PR body<br/>Generated with Claude Code"]
        Br["branch prefix<br/>codex/…"]
    end
    L & T & Bd & Br --> V{distinct agents voted}
    V -->|0| U[unknown → excluded]
    V -->|"≥2"| X[conflict → excluded]
    V -->|1| A[agent]
    A --> P{"≥ 30 PRs for this agent?"}
    P -->|no| O[other]
    P -->|yes| K[keep label]
```

Patterns live in `AGENT_PATTERNS` (one regex list per agent per source). Matching
is anchored on purpose (a `claude/` prefix, not just any branch containing "claude"), trading recall for precision.

| Evidence available | claude | codex | other | unknown |
|---|---|---|---|---|
| metadata only (login + branch) | 44 | 89 | 13 | 3,928 |
| + trailers + PR bodies (full S3 run) | 1,185 | 88 | 14 | 2,487 |

Full run also found copilot 92 and cursor 30, plus 178 `conflict` PRs. Conflicts are mostly
multi-commit PRs whose trailers name two agents (claude+cursor 79, claude+copilot 43), and
94 of them come from one repo. 30 repos use two or more named agents. Evidence: body+trailer 686,
trailer only 551, branch only 91, body only 38.

**Open:** 100-PR hand check (A3), PRs-per-agent gate (A4), recall gap vs loose matching (A11).

---

## S5 · How-detail scoring <a id="s5"></a>
`s5_spec_text.py` (Track A, `make spectext`) → `spec_text`; `s5_score.py`, `prompts/score_how_detail.md`, `annotation/rubric.md` (Track B) → `spec_score_raw`, `spec_score` · 🟡 spec text loader done (#10); LLM runner done (#14), runs on claude + codex + mistral (vibe); Google Hydrogen (replaces deprecated Gemini) not wired yet ([D16](decisions.md#d16), [D17](decisions.md#d17)). Env `RQ3_LIMIT=N` for smoke runs; throttle/backoff knobs under `scoring` in config

```mermaid
flowchart LR
    B[pr_spec_bundle] --> T["spec_text table (make spectext)<br/>spec(s) at base sha → first PR commit → merge sha<br/>+ proposal/plan/design/tasks siblings"]
    T --> P["prompt<br/>truncate at 60k chars, logged"]
    P --> M1["claude CLI<br/>Sonnet 5.5 · effort low"]
    P --> M2["codex CLI<br/>gpt-6-luna"]
    P --> M4["vibe CLI<br/>Mistral Large 4"]
    M1 & M2 & M4 --> J["parse JSON<br/>{score, evidence[], rationale}"]
    J --> R[(spec_score_raw)]
    R --> AG{"aggregate()"}
    AG -->|"≥2 agree"| MJ[majority]
    AG -->|all differ| MD[median]
    MJ & MD --> S[(spec_score<br/>score · mean · spread)]
```

**Which version of the spec** ([D6](decisions.md#d6)):

```mermaid
flowchart TD
    P[spec path in bundle] --> Q1{"exists at PR base_sha?"}
    Q1 -->|yes| B["rule = base<br/>(spec pre-dated the PR)"]
    Q1 -->|no| Q2{"PR commits reachable?<br/>else git fetch refs/pull/N/head"}
    Q2 -->|yes| F["rule = first_add<br/>earliest PR commit containing it"]
    Q2 -->|no| Q3{"exists at merge_sha?"}
    Q3 -->|yes| M["rule = merge<br/>(squash-merged; may include post-hoc edits)"]
    Q3 -->|no| X[missing → reported]
    B & F & M --> S["+ siblings in spec dir and OpenSpec change root<br/>proposal · plan · design · tasks · requirements · data-model · research · quickstart"]
```

**Full run (2026-11-08):** text recovered for every PR with GitHub data. Versions came from
`first_add` 11,627, `base` 1,101, `merge` 8. The only gaps are 45 PRs from
one repo (`carverauto/serviceradar`). GitHub lists them as merged but with **0 commits and no merge
commit**, because the repo's history was rewritten. They're excluded ([D12](decisions.md#d12)). Bundle length: median 21k chars, p90 84k, p99 471k,
max 4.5M. **657 PRs (16%) exceed the 60k-char cap**, which needs a decision before #17 (see #31).

Validation: a stratified human set, two annotators, Krippendorff α (see [04](04-sampling-and-validation.md)).

---

## S6 · Fix detection <a id="s6"></a>
`s6_fixes.py` · **`gh_followup_commit`, `gh_commit`, `gh_pr`, clones → `fix_commit`, `pr_fixes`** · 🟡 implemented (#6); validation open (#7)

```mermaid
flowchart TD
    C["follow-up commit c<br/>default branch, within window,<br/>touches ≥1 of the PR's code files"] --> R{"classify_message(c)"}
    R -->|revert| RV{"reverts_pr?<br/>sha · #N · title"}
    RV -->|yes| REV[reverts_30d += 1]
    R -->|non_defect<br/>docs/chore/bump/format| X[ignore]
    R -->|other| X
    R -->|fix| SF[samefile_fixes += 1]
    SF --> SZZ{"SZZ: lines c deletes/changes<br/>blame (at c^) to a PR commit?"}
    SZZ -->|yes| FX[fixes_Nd += 1 · primary]
    SZZ -->|no| X2[same-file only]
```

How SZZ links a fix back to a PR:

```mermaid
gitGraph
    commit id: "base"
    branch agent-pr
    commit id: "P1: add login()"
    commit id: "P2: add tests"
    checkout main
    merge agent-pr id: "merge PR #12"
    commit id: "unrelated"
    commit id: "fix: null token in login()" type: HIGHLIGHT
```

`git diff -U0 fix^ fix` gives the changed line ranges. `git blame fix^ -L a,b` names
the commit that last wrote those lines. If that commit is P1 or P2, the fix counts for PR #12.

**Implementation details:**
- **One SZZ per fix commit**, not per (PR, commit) pair. The blame is computed once over the
  union of files across the PRs it follows, cached in `data/cache/szz`, and intersected with
  each PR's commits. 70,018 fix pairs collapse to 18,187 blames.
- **PR commits = `gh_commit` shas ∪ merge sha.** A squash merge puts only the merge commit on
  the default branch, so blame points at it (`szz_via_merge_only` flags these).
- **Blame range `base..fix^`.** `base` is the base of the earliest-merged PR that the fix follows.
  Older lines are range boundaries and can never be PR lines, so the answer doesn't change.
- **`core.commitGraph=false`** on every git call. Blobless clones plus the commit-graph
  intermittently fail lazy fetches ("in the commit graph file but not in the object database").
- **SZZ errors aren't cached.** `szz_errors` counts them per PR; rerunning `make fixes` retries
  only those.
- Follow-up classes over 203,495 (PR, commit) pairs: other 101,624 · fix 70,018 ·
  non_defect 30,440 · revert 1,413.

**Full run (2026-11-08):** 4,015 traceable PRs. **1,572 (39%) have ≥1 SZZ fix within 30 days**
(mean 1.27, median 0, p90 3, p99 16, max 56; 61% zeros), and 2,824 have ≥1 same-file fix. 8,627
SZZ (PR, fix) links over 5,527 distinct fix commits; **46% of the links come only through the
merge sha** (squash merges), so the merge-sha rule matters. Only 8 PRs have a revert
within 30 days, too few to model as R10. SZZ errors: 48 commits across 19 PRs (0.5%).

---

## S7 · Frame and model <a id="s7"></a>
`s7_baseline.py`, `s7_controls.py`, `s7_frame.py`, `analysis/model.R` · **all → `data/frame.parquet` / `frame.csv` → model output** · ⬜ skeleton

**Baseline churn** (`make baseline` → `pr_baseline`, [D13](decisions.md#d13)). Files that change
often get "fixes" whatever the spec said. For each PR, count the distinct default-branch,
non-merge commits in the 90 days (`baseline.window_days`) before the PR was **created** that touch
at least one of its code files, excluding the PR's own commits and merge commit, then divide by
the weeks of exposure: the window, or the repo's age if the repo is younger (at least
`baseline.min_exposure_days` = 7). The file set is the one S3/S6 count fixes on (code files the PR didn't
delete). Runs on the S3 clones in seconds, with no network calls.
Full run (2026-11-08): 4,060 PRs in 479 repos, all computed; 3,748 (92%) had ≥1 earlier commit
to their files; 1,128 (28%) are in repos younger than the window, and 152 sit at the 7-day floor.
`baseline_churn` commits/week: median 1.9, p75 5.8, p90 13.5, p99 46.7, max 255.

**Task type and complexity** (`make controls` → `pr_controls`, [D20](decisions.md#d20)). Rules only,
no LLM. `task_type` ∈ {feature, bugfix, refactor, docs, infra, other} from the PR title: a
conventional-commit prefix, then ordered keyword rules, then `other` (patterns in `controls:` of
`config.yaml`). `complexity` is the count of distinct directories (two path levels) among the PR's
non-deleted code files. It never reads the spec, so it can't absorb the exposure. Nothing is
dropped: one row per `pr_candidates` PR, and the funnel (`s7_controls`) records the row count
and the PRs with no code directory. D20 states that a preliminary model without these controls was
seen before the rules were fixed.

```mermaid
flowchart LR
    B[pr_spec_bundle] & C[pr_candidates] & A[pr_agent] & S[spec_score] & F[pr_fixes] & G[gh_pr] & PB[pr_baseline] & PC[pr_controls] --> FR["FRAME_SQL<br/>1 row per PR<br/>agent ∉ unknown/conflict"]
    FR --> PQ[(frame.parquet + frame.csv)]
    PQ --> R["model.R<br/>glmmTMB nbinom2<br/>(1 | repo)"]
    R --> H1[H1 IRR] & H2[H2 LRT + slopes] & D[DHARMa diagnostics] & RB[robustness suite]
```

The column names in `FRAME_SQL` are the contract with `model.R`. Change both together.
`make frame` writes both `data/frame.parquet` and `data/frame.csv`; `model.R` reads the CSV with
base R because `arrow` doesn't install here (`merge_month` is read as text and made a factor).
`reports/frame.csv` is a committed copy of the frame behind the reported results (D22), so
`Rscript analysis/model.R reports/frame.csv <out_dir>` reproduces them without mining or scoring.

**Model and robustness** (`make model` → `reports/model_results.md`, `reports/robustness.csv`).
`analysis/model.R [frame.csv] [out_dir]` fits the frozen primary model from
[05](05-analysis-plan.md) (incl. `task_type` and `complexity`; the reference agent is the largest
named agent, never `other`), prints H1 (IRR + Wald 95% CI), the H2 LRT and per-agent slopes
(`emtrends`), and DHARMa dispersion, zero-inflation and uniformity tests. It then runs R1–R10, one
`how_detail` IRR + CI row per variation (R7 gives one row per level plus a linearity LRT; R8 runs only
if DHARMa flags excess zeros; R10 is logistic, so its estimate is an odds ratio). R11 is not run: its PRs
aren't in the frame. A fit that doesn't converge is retried once with `optim`/BFGS, never has terms
dropped, and is reported with its warnings and a `converged` flag. The forest plot is still to do (#20).

**Included vs excluded** (`make compare` → [`reports/included_vs_excluded.md`](../reports/included_vs_excluded.md),
[D14](decisions.md#d14)). The frame drops `unknown`/`conflict` agents, so this compares the
1,409 included PRs with the 2,606 excluded ones (same population otherwise) by SMD on spec
words, PR churn, repo size, merge month, SDD tool and repo language. Run 2026-11-08: 11 of the
comparisons exceed 0.1. The largest are SDD tool (speckit 44% of included vs 26% of excluded),
C++ and Rust repos, and repo files (conflict PRs come mostly from one big repo). Spec words, churn and merge
month differ by 0.12–0.15, and repo size in KB doesn't differ (0.02). This goes in the threats section.
