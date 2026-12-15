# One target per pipeline stage. Every stage is idempotent: rerunning it
# replaces its own output tables and nothing else.
PY ?= uv run python -m rq3

.PHONY: setup download profile filter link mine agent spectext score fixes baseline controls compare frame model draw test lint all clean-db disk clean-all

setup:            ## install deps (Python 3.12 via uv)
	uv sync --all-extras

download:         ## S0a: fetch SpecMine Parquet tables from Hugging Face
	$(PY) download

profile:          ## S0b: load tables into DuckDB, write reports/profile.md
	$(PY) profile

filter:           ## S1: inclusion funnel -> table pr_candidates
	$(PY) filter

link:             ## S2: spec <-> PR links -> table pr_spec_link
	$(PY) link

mine:             ## S3: GitHub GraphQL + partial clones -> gh_* tables
	$(PY) mine

agent:            ## S4: agent attribution -> table pr_agent
	$(PY) agent

spectext:         ## S5a: spec bundle text as the agent saw it -> table spec_text
	$(PY) spectext

score:            ## S5: 3-LLM how-detail scoring -> table spec_score
	$(PY) score

fixes:            ## S6: post-merge fix detection -> table pr_fixes
	$(PY) fixes

baseline:         ## S7: baseline churn from clones -> table pr_baseline
	$(PY) baseline

controls:         ## S7: task_type + complexity controls -> table pr_controls
	$(PY) controls

compare:          ## S7: included vs excluded PRs -> reports/included_vs_excluded.md
	$(PY) compare

frame:            ## S7a: analysis frame -> data/frame.parquet + frame.csv
	$(PY) frame

model:            ## S7b: NB GLMM + robustness R1-R10 in R -> reports/model_results.md, robustness.csv
	Rscript analysis/model.R

# profile comes after the stages that log to the funnel table, so its funnel is complete
all: filter link mine agent spectext score fixes baseline controls profile compare frame model

draw:             ## draw a validation sample: make draw SET=V2 (writes annotation/)
	uv run python -m rq3.validation draw $(SET)

test:
	uv run pytest -q

lint:
	uv run ruff check src tests

clean-db:         ## drop the DuckDB file (raw Parquet and caches are kept)
	rm -f data/rq3.duckdb

disk:             ## show disk used by this project (see CLEANUP.md)
	@du -sh data/raw data/rq3.duckdb* data/cache data/clones data/frame.parquet data/frame.csv .venv 2>/dev/null || true
	@du -sh ~/.local/share/uv/python/cpython-3.12* \
	  ~/.claude/projects/-Users-aryamantepal-Desktop-school-CS520-FinalProject 2>/dev/null || true

clean-all:        ## delete ALL local data, clones, caches and .venv (asks first; see CLEANUP.md)
	@echo "Deletes data/raw data/rq3.duckdb* data/cache data/clones data/frame.parquet data/frame.csv .venv"
	@echo "Back up data/cache/llm first if the paper isn't final."
	@read -p "Type DELETE to continue: " ans && [ "$$ans" = DELETE ] || (echo aborted; exit 1)
	rm -rf data/raw data/rq3.duckdb data/rq3.duckdb.wal data/cache data/clones data/frame.parquet data/frame.csv .venv
	@echo "Done. Things outside the repo are listed in CLEANUP.md."
