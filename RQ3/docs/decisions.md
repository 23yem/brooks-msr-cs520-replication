# Decisions

One entry per choice someone could reasonably make differently. The code cites these IDs.
Format: **decision** · why · alternatives · date.

### D1
**The follow-up window is measured from our mining date (2026-11-07), not the SpecMine snapshot.**
We mine post-merge commits ourselves, so the snapshot cutoff doesn't limit us.
With the snapshot as cutoff, only 1,530 PRs would have a 90-day window. With the mining date, all of them do.
*Alt:* the snapshot (2026-07-11), which loses 69% of PRs. · 2026-11-07

### D2
**H3 (merge rate) is blocked.** All 5,979 SpecMine PRs are merged, so there's no
unmerged comparison group. *Alt:* mine closed-unmerged spec-touching PRs from GitHub
for the same repos (issue B10 decides). · 2026-11-07

### D3
**Guidance specs exclude OpenSpec `living` specs, `config` files, removed files, and stubs.**
Living specs (`openspec/specs/**`) are merged summaries written after implementation,
so they are not what the agent was told. Config files are templates. Stub flags come
from SpecMine (`is_tiny`, `has_unfilled_placeholder`, `has_lorem`). · 2026-11-07

### D4
**Tier A = co-change + an explicit reference; Tier B = co-change only.** Explicit means a
`spec_links` `pr` ref equal to the PR number, or the spec's `Feature Branch:` header equal to
the PR head branch. Tier A only is robustness check R3. · 2026-11-07

### D5
**Archive-mode PRs are kept in the primary analysis.** OpenSpec's apply-and-archive
flow often implements and archives in one PR. R5 restricts to `proposal` mode. · 2026-11-07

### D6
**We score the spec as the agent saw it.** That is the version at the PR's base commit
if the file existed there, else the version in the first PR commit that adds it, plus
sibling plan/design/tasks files in the same directory (and in the OpenSpec change root).
If the PR's commits are unreachable even after fetching `refs/pull/N/head`, we fall back
to the merge commit and label it `merge`. *Alt:* always use the merged version, which
can be rewritten to match the code after the fact. Implemented in `s5_spec_text.py` (#10). · 2026-11-07

### D7
**Score aggregation: majority of 3, median if all differ; the mean is kept for R4.** · 2026-11-07

### D8
**One row per PR, not per spec.** A PR's guidance is the bundle of all its guidance
specs, and we score the bundle once. Specs with several PRs show up in several rows,
and the repo random effect absorbs most of that dependence. · 2026-11-07

### D9
**Agent patterns are anchored, favoring precision over recall.** For example, a `claude/`
branch prefix counts, but "claude" anywhere in a branch name does not. Unknown and
conflict PRs are excluded and reported. · 2026-11-07

### D10
**Living-only PRs stay excluded from the primary analysis; R11 adds them back.** Issue #11
found that of 164 PRs that look like Claude's in the metadata (loose matching), 163 reach
S2 but only 53 survive it. The cause is S2, not the agent regexes: 114 of the 164 come
from one repo (`theoden8/webspace_app`), and most of its PRs edit only
`openspec/specs/**` living specs. Across all candidates, 686 PRs in 126 repos are
living-only. A living spec describes the current system, not the requested change, so
it doesn't measure guidance; R11 scores those PRs on the base-commit living spec.
Side findings: (a) per-agent counts can be dominated by one repo, so S4 reports PRs *and*
repos per agent and H2 uses the repo random effect; (b) `jessica-claude[bot]` (9 PRs) is
a custom-named bot that anchored login patterns don't match, and V2 (#3) decides. · 2026-11-07

### D11
**S5 runs through local CLIs on subscription usage, not APIs.** Models: Claude Opus 5.5 (Sonnet 5.5 since [D18](#d18))
(`claude -p`, effort low), GPT (`codex exec`, default model `gpt-6-sol`), and Gemini 3.8 Flash
(`gemini` CLI). Grok is dropped for now because of usage limits. Consequences: no
temperature control, so reproducibility rests on the response cache plus a recorded
model and CLI version per call; usage limits throttle throughput, and the cache makes
stops resumable; each call runs in an empty temp dir so repo context can't leak into the
prompt. *Alt:* API keys (temperature 0, Batch API), rejected for cost. · 2026-11-07

### D12
**PRs whose commits GitHub no longer has are excluded.** 45 PRs, all from
`carverauto/serviceradar`, come back from GitHub as merged with 0 commits and no merge commit
(the history was rewritten after merge). We can't recover the spec version the agent saw
(D6), and SZZ has no PR lines to blame, so they leave the funnel at S5a/S6. Checked
2026-11-08 via the REST API (`pulls/2611`: merged=true, commits=0). · 2026-11-08

### D13
**`baseline_churn` counts commits to the PR's own code files in the 90 days before the PR
was created, in commits/week.** Same file set as the outcome (code files the PR didn't delete,
as S3/S6 use), so the control measures churn on exactly the files fixes are counted on. The
window ends at `created_at`, not `merged_at`, so none of the PR's own work leaks in, and the PR's
commits and merge commit are excluded by sha too. Non-merge, default-branch commits only;
renames aren't followed (`--no-renames`, same as S3), so a file renamed in the window loses
its history under the old name. A file the PR adds has no history and contributes 0.
The rate's denominator is the exposure: the window, cut short when the repo's first commit falls
inside it, floored at 7 days (`baseline.min_exposure_days`). 28% of PRs are in repos younger than
90 days, and dividing by the full window would make them look cold. Commits are counted one by one,
not per first-parent merge, the same way S6 counts fixes. So a repo that merges feature branches
without squashing gets more commits per change, on both the control and the outcome.
*Alt:* repo-wide commits/week (doesn't separate hot files from a busy repo); all files the PR
touched incl. specs and deletions (doesn't match the outcome's file set). Outcomes had been
computed (S6) but the analysis plan already named this control before them. · 2026-11-08

### D14
**Included vs excluded PRs are compared by SMD, on log1p for counts and per level for
categories.** Population: PRs that pass every filter except the agent one (`pr_spec_bundle`
with traceable history), so the only difference between the groups is S4. Counts (spec words,
churn, repo size, PRs in repo) are heavily right-skewed, so a raw-scale SMD would be driven by
a few huge PRs; log1p matches how the model enters them. Each level of a categorical (SDD tool,
repo language with the `compare.top_languages` = 8 most common kept and the rest pooled) gets an SMD on its 0/1
indicator. Merge month is one numeric variable (months since 2025-01). Language and repo size
come from SpecMine's repo metadata (`spec_files.repo_language`, `repo_size_kb`,
`repo_trees.n_entries`). *Alt:* a single omnibus test (χ², KS), which flags trivial
differences at n = 4,000; the SMD is scale-free and has the 0.1 convention. · 2026-11-08

### D15
**Validation samples: exact size, floor per stratum, populations that can be checked.**
`sampling.allocate` gives each stratum `min(floor, size)` and splits the rest in proportion
to size (largest remainder), so a sample has exactly `n` items. The first version floored each
stratum's proportional share and then applied the floor, which overshoots `n`. No sample had been drawn
with it. Sizes and floors are in `config.yaml` under `validation`. Populations: **V2** = `pr_agent` rows
whose PR GitHub still has (`gh_pr` ok; 4,060), strata = `agent` including `unknown` and
`conflict`, floor 8 (claude 19, unknown 41, conflict/copilot/codex/cursor/other 8 each).
**V1** is two-stage, because G4 decides per PR: 100 PRs stratified by `link_tier`, floor 30
(A 70, B 30), then one guidance link per PR picked by seeded hash. That way PRs with many links
(Tier B averages 5.6 against 2.2 for Tier A) don't dominate, and links from one PR aren't
treated as independent. **V1, V4 and V5 draw only from the PRs the model uses**: named agent
(S4) and traceable history (`pr_fixes`), 1,409 PRs, because each gate is about the analysis
population. V2 keeps `unknown`/`conflict`, which recall needs.
**V4** = (PR, fix commit) pairs that count toward `fixes_30d` (class `fix`, SZZ true, ≤ 30 days)
for those PRs (1,654 pairs), SRS of 100: the gate is about the primary outcome. **V5** = SRS of
50 of those PRs. The labeler reads the PR's follow-up commits within 30 days (S3's candidates:
default-branch commits touching its code files), listed without S6's verdicts in
`V5_followups.csv`. A true fix that touches none of the PR's files is outside what S6 can find,
and V5 doesn't count it either.
Label templates list items in seeded hash order, so labelers don't work through one predicted
agent at a time. **Each set's hash order is salted with its name** (`sha256("520:V2:<id>")`). Without the salt,
sets over the same ids pick the same top-ranked items: the first, unsalted draws put all 50 V5 PRs
inside V2. All sets were redrawn with the salt on 2026-11-08, before anyone labeled
anything and before any PR with a manifest was merged. The reason was independence between
sets, not the content of a draw.
*Alt:* equal allocation (wastes labels on 14 `other` PRs while starving
`unknown`, which recall needs). · 2026-11-08

### D16
**A configured scoring model whose CLI is missing is skipped with a loud warning, not an
error; a model that hits a usage limit past its backoff is dropped for the rest of the run.**
Gemini's CLI isn't installed, and we don't want that to block claude + codex scoring. The
skipped model writes no `spec_score_raw` rows, so `spec_score.n_models` (and the `s5_score`
funnel) shows how many models each score rests on. A score from 2 models falls back to the
D7 rule (a tie resolves to the lower score, `median_low`), so the final run must have all
three CLIs, or the paper must state that it used two. Usage-limit stops leave NULL rows with
the error; only parseable responses are cached, so a rerun resumes from the cache and
retries only the missing calls. *Alt:* fail the stage when any CLI is missing (blocks
all progress on one absent tool). · 2026-11-30

### D17
**The GPT scorer is `gpt-6-luna`, and Mistral Large 4 (via the `vibe` CLI) is added as a
scorer.** Codex on our ChatGPT account rejects `gpt-6-sol` and `gpt-6-astra`; `gpt-6-luna`
is the only GPT model it accepts. Mistral was added because the gemini CLI isn't available
yet, so a third model is needed for the D7 majority to be meaningful. Decided after a
5-PR smoke test only (scores seen for those 5; no full run, no outcomes). If gemini is
added later, 4 models can tie 2–2; D7 then falls back to `median_low`. Fix the model
set before the full run (#17). *Alt:* wait for gemini (blocks scoring). · 2026-11-30
*Update 2026-11-30:* Gemini is being deprecated in favour of Google's Hydrogen, so the
Gemini 3.8 Flash entry is removed from `scoring.models`. Hydrogen can be added as a fourth
scorer if it gets a headless CLI before the full run. A manual spot check of the same 5 PRs
in the Hydrogen app (pasted prompts, not part of any table) scored 3,3,2,1,2 vs the
3-model majority 3,3,3,2,2: one level stricter on the two borderline specs.

### D18
**The Claude scorer is Sonnet 5.5 (effort low), not Opus 5.5, and S5 calls the models in
parallel.** The full run (#17) showed Opus on our subscription gets through only about
220–280 PRs per 5-hour usage window (shared with all other Claude use), so 4,015 PRs would
take about two weeks; GPT and Mistral would finish in about 1.5 days. Sonnet uses far less
quota per call. This is a resource constraint of the study, reported as a limitation: the
Claude scorer is a mid-tier model, not the strongest one. The ~280 Opus scores already in the
cache are not used (the cache key includes the model, so Sonnet rescores those PRs). Scores
had been seen for the first ~680 PRs (GPT, Mistral) and ~280 (Opus); no fix outcomes or
model results existed yet. Also: each model gets its own pool of
`scoring.workers_per_model` threads and all models run at once. This changes speed only:
each (PR, model) call, its prompt and its cache entry are the same as before.
*Alt:* keep Opus and rerun after each reset (~2 weeks); Opus on a random subset as a
cross-check only. · 2026-11-30

### D19
**The Claude scorer runs with Claude Code's prompt caching off (`DISABLE_PROMPT_CACHING=1`).**
Each call writes a 1-hour prompt cache (`cacheCreationEphemeral1hInputTokens` ≈ the whole
prompt), and no later call reads it, because every prompt is a different spec. A
cache write costs more than plain input, so it only uses up subscription quota faster.
Caching doesn't change the model's output, and our response-cache key (cli, model,
effort, prompt) is unchanged, so the 1,502 Sonnet scores already cached stay valid. The rest
of the environment is passed through, so `CLAUDE_CONFIG_DIR` chooses the subscription
account; the account changes quota only, not the prompt, model or cache key.
Scores had been seen for ~1,500 PRs (Sonnet) and ~4,000 (GPT, Mistral); no fix outcomes
or model results existed yet. *Alt:* leave caching on (default; ~2× input cost per call).
· 2026-12-02

### D20
**`task_type` and `complexity` are rules over the PR title and the PR's file paths; no LLM.**
`task_type` ∈ {feature, bugfix, refactor, docs, infra, other}. First a conventional-commit
prefix (`feat(x):`, `fix:`, `[Feature]`; map in `controls.prefixes`), then the first matching
whole-word keyword rule (`controls.keywords`, where the order is part of the rule, so "Add X,
fix Y" is a bugfix), then `other`. `test`, `perf`, `style` and `revert` prefixes map to `other`.
`complexity` = number of distinct directories (first `controls.complexity_dir_depth` = 2 path
levels) among the PR's non-deleted code files, so it measures how many parts of the
codebase the task spans. PR size is already controlled by `log1p(pr_churn)` and
`n_code_files`. Spec-derived measures (task lines like `- [ ] T012`, requirement or scenario
headings) were considered and rejected: they measure how much the spec says, which is
the exposure, so they would absorb part of the how-detail effect. Titles are English-biased
(some are Chinese or free text), so many PRs land in `other`. That is an accepted
measurement error. Both enter the frozen model as listed in docs/05 (`task_type` as a factor,
`complexity` as the raw count, as the plan writes it); the plan itself is unchanged.
**Honest disclosure:** a preliminary H1/H2 model *without these two controls* had been run, and
its result seen, on 2026-12-02, before these rules were chosen. The rules were written from
the title and path conventions above, not tuned to move the how-detail estimate, and they were
not revised after that. The model with them was run once on a DB snapshot to test the code, and
its output was printed, but nothing was changed in response. The controls are listed in the frozen plan, so this
completes the plan rather than changing it, but a reader should know the order of events.
*Alt:* LLM-labelled task type and difficulty (quota is exhausted, and adds another scorer's
noise); spec task-line counts (see above). · 2026-12-02

### D21
**Lean `claude -p` call for S5 scoring: cut Claude Code's own context from the input.**
`call_model` now passes `--system-prompt "You are a careful annotator. Follow the user's
instructions exactly and answer only in the requested JSON format." --strict-mcp-config
--disable-slash-commands --setting-sources ""` (and still `DISABLE_PROMPT_CACHING=1` and the
inherited env, so `CLAUDE_CONFIG_DIR` picks the account and auth stays OAuth/subscription;
`--bare` is not usable because it needs an API key). *Why:* measured 2026-12-02, a call for
a ~6k-token spec sent ~71k input tokens, the excess being Claude Code's default system prompt,
plugins, skills, MCP and hooks; this exhausted the 5-hour limit after ~137 calls while GPT and
Mistral never hit theirs. The flags cut fixed overhead to ~570 tokens (mean 11.4k input per
call in the check). *Equivalence check:* 20 seeded-random already-scored specs re-scored with
the lean flags gave the same score in 17/20 and within 1 in 20/20. The cache key (cli, model,
effort, prompt) is unchanged, so the 1,639 Sonnet answers cached before this date stay valid.
**Disclosure:** answers cached before 2026-12-02 used the default Claude Code system prompt;
the rest use the lean one. A preliminary H1 result had been seen (2026-12-02), but this change
is about cost, not results. *Alt:* API key with `--bare` (not available); drop Sonnet and use
GPT and Mistral only (loses a third scorer). · 2026-12-02

### D22
**Commit the analysis frame behind the reported results as `reports/frame.csv`, an exception to
"never commit data".** It is the `data/frame.csv` written by `make frame` on 2026-12-03 21:28
(1,409 PRs, 211 KB, SHA-256 `c2210e44f066ea7cbf40d5e46db9b95a0d606dcdb8872afc33cacf41e83062a9`),
the run behind `1e44fda`. *Why:* the submission must let a reader rerun the models without
re-mining GitHub or repeating the LLM scoring. On 2026-12-13, `Rscript analysis/model.R` on this
file reproduced `reports/model_results.md` and `reports/robustness.csv` byte for byte. It holds
only per-PR counts, scores and covariates with public repo names and PR numbers, no spec text.
It is a frozen snapshot: `make frame` still writes `data/`, and a new frame replaces this copy
only together with the results it produced. Outcomes had been seen; this changes no result.
*Alt:* keep `data/` out of git and ship the frame outside the repo (a reader can't check the
link to the reported numbers); commit `frame.parquet` (R here reads the CSV). · 2026-12-13
