# AGENTS.md

Rules for anyone, human or AI coding agent, changing this repo. Read this first,
then [docs/02-architecture.md](docs/02-architecture.md).

## What this project is
An empirical study (MSR 2027 Mining Challenge) of whether spec how-to-build detail
predicts post-merge fixes in agent-written PRs. Correctness of the *measurement* matters
more than speed of the code: a silent bug in a filter changes the paper's result.

## Ground rules
1. **Config, not constants.** Thresholds, windows, model IDs, and seeds live in
   `config/config.yaml`. A stage must not hard-code anything that changes a result.
2. **One stage, its own tables.** Each `src/rq3/stages/sN_*.py` exposes `run(cfg, con)`
   and writes only the tables listed in its docstring (and in
   `src/rq3/stages/__init__.py`). Re-running a stage replaces its tables (idempotent).
3. **Log every exclusion.** Any filter that drops PRs records its counts via
   `db.record_funnel()`. The paper's attrition table comes from the `funnel` table.
4. **Cache every external call.** GitHub and LLM calls go through `cache.DiskCache`.
   Never call an API in a loop without it; quota is shared and finite.
5. **Track every byte you leave behind.** Anything that writes outside `data/`, or outside the
   repo folder (a new cache, a tool install, clones), gets a row in `CLEANUP.md` in the same PR.
6. **Never commit data.** `data/` is gitignored. Commit only small derived artifacts:
   `reports/*.md`, `annotation/**` (manifests and human labels), and the frozen
   `reports/frame.csv` snapshot (D22).
7. **Samples are drawn, not picked.** Validation sets come from `rq3.sampling` with the
   config seed, and the manifest is committed *before* anyone labels it. Never redraw
   a sample because you don't like it.
8. **The analysis plan is frozen.** `docs/05-analysis-plan.md` fixes the model before
   outcomes exist. Changing it needs a `docs/decisions.md` entry that says why, and
   whether the outcomes had been seen yet.
9. **Design choices get a decision record.** Any rule that someone could reasonably
   choose differently (a regex, a role filter, an aggregation) gets a `D<n>` entry in
   `docs/decisions.md`, and the code cites it.

## Workflow
- Pick an issue, assign yourself, branch `<issue#>-short-name`, and open a PR that
  says `Closes #<n>`. Keep PRs to one issue.
- Before pushing: `make test lint`. New logic needs a test in `tests/` on the
  synthetic fixtures (`tests/conftest.py`). Extend the fixtures rather than downloading data in tests.
- If a change moves a funnel number, paste the before/after counts in the PR.
- Update the docs in the same PR: the stage's section in `docs/03-stages.md`, and the
  README status diagram when a stage changes state.

## Environment
- Python 3.12 via `uv` (`uv sync --all-extras`). Run stages with `make <stage>` or
  `uv run python -m rq3 <stage>`.
- DuckDB file `data/rq3.duckdb` allows **one writer at a time**: don't run two stages
  at once. Read-only inspection: `duckdb.connect('data/rq3.duckdb', read_only=True)`.
- Secrets in `.env` (see `.env.example`). S3 falls back to `gh auth token`.
- R (for `analysis/model.R`) needs `glmmTMB emmeans DHARMa dplyr`.

## Data gotchas (learned the hard way)
- `pull_requests.tool` is the **SDD tool** (openspec, speckit), *not* the coding agent.
- `pull_requests` has duplicate rows: the same PR is discovered under two tools. S1 dedupes.
- Every SpecMine PR is merged, so merge rate can't be studied from SpecMine alone.
- OpenSpec `living` specs (`openspec/specs/**`) are merged summaries written after the
  fact. They are not what the agent was told, so S2 excludes them as guidance.
- `spec_files` can hold the same (repo, path) under more than one blob URL. S2 keeps the latest.
- `spec_links.target` for `rel='pr'` looks like `#123`.
