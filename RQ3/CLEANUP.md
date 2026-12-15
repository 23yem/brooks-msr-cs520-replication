# Cleanup: everything this project puts on your machine

Run `make disk` to see current sizes. Run `make clean-all` when the project is over. It
asks before deleting anything. Sizes measured 2026-11-08.

## Inside the repo folder (removed by `make clean-all`)

| Path | What | Size | Notes |
|---|---|---|---|
| `data/raw/` | SpecMine Parquet download | 1.1 GB | re-downloadable (`make download`) |
| `data/rq3.duckdb` (+ `.wal`) | pipeline database | ~3.5 GB | rebuilt by rerunning the stages |
| `data/cache/github/` | GitHub API responses | 47 MB | |
| `data/cache/szz/` | SZZ blame results (S6) | small | reruns skip cached commits |
| `data/cache/llm/` | LLM scoring responses | — | **keep a copy until the paper is final**: it's the usage quota spent |
| `data/clones/` | partial git clones of 479 repos | 9.7 GB | needed for SZZ (#6) and baseline churn (#9) |
| `data/frame.parquet`, `data/frame.csv` | analysis frame (R reads the CSV) | small | |
| `rerun-rq3/` | model results from the README's "Reproduce Table 4" command (gitignored) | ~6 KB | `make clean-all` doesn't remove it: `rm -rf rerun-rq3` |
| `.venv/` | Python environment | 213 MB | `uv sync` recreates it |

## Outside the repo folder (listed by `make disk`; delete by hand)

| Path | What | Size | How to remove |
|---|---|---|---|
| `~/.local/share/uv/python/cpython-3.12*` | Python 3.12, installed by uv for this project | ~73 MB | `uv python uninstall 3.12`, unless another project uses it |
| `~/.cache/uv/` | uv's package cache (shared by every uv project) | varies | `uv cache clean`, optional |
| `~/.claude/projects/-Users-aryamantepal-Desktop-school-CS520-FinalProject/` | Claude Code memory and transcripts for this project | ~4 MB | `rm -rf` that folder |
| `/private/tmp/claude-501/…FinalProject…` | Claude Code scratch files | small | the OS clears `/tmp`. Or `rm -rf /private/tmp/claude-501/-Users-aryamantepal-Desktop-school-CS520-FinalProject` |
| `/opt/homebrew/Cellar/r/` + R packages under it (glmmTMB, emmeans, DHARMa, dplyr) | R 4.6 for `analysis/model.R` (S7b), installed with Homebrew | ~1 GB | `brew uninstall r`, then `brew autoremove` |
| `~/.vibe/logs/`, `~/.vibe/vibehistory` | Mistral vibe CLI session logs from S5 scoring calls (shared with other vibe use) | small | delete the S5-era entries, or leave them |

**S5 scoring temp dirs:** each CLI call makes and deletes an empty `rq3-llm-*` dir under the system temp dir (`tempfile`); nothing persists. LLM responses are cached in `data/cache/llm/` (inside `data/`).

**Not created:** CLI scoring runs with `--no-session-persistence` (claude) and `--ephemeral`
(codex), so they leave no session history. No API keys were made. GitHub access uses your existing
`gh` login.

## On GitHub (manual)

`aryamantepal/CS520-Final` holds the code, issues, labels and milestones. Archive it
(Settings → Archive) to keep it read-only, or delete it with `gh repo delete aryamantepal/CS520-Final`.
**Export anything you need for the paper first.**

## Rule for new stuff
Anything new that writes outside `data/`, or outside the repo folder, gets a row in this file
in the same PR (see AGENTS.md).
