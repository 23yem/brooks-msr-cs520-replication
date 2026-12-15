"""Human-validation sets (docs/04-sampling-and-validation.md).

Each set has a module with `draw(cfg, con)`, which writes the sample manifest
(annotation/samples/V<k>.csv) and blank label templates. Run with
`make draw SET=V2` (or `python -m rq3.validation draw V2`). Draws are deterministic
(config seed, salted with the set name so sets are independent), and a manifest is
never overwritten once it exists: AGENTS.md rule 7.
"""
from __future__ import annotations

import csv
from pathlib import Path

from rq3.config import Config
from rq3.sampling import _rank, write_manifest


def pr_url(repo: str, number: int) -> str:
    return f"https://github.com/{repo}/pull/{number}"


def commit_url(repo: str, sha: str) -> str:
    return f"https://github.com/{repo}/commit/{sha}"


def manifest_path(cfg: Config, name: str) -> Path:
    return cfg.path("annotation") / "samples" / f"{name}.csv"


def label_path(cfg: Config, name: str, who: str) -> Path:
    return cfg.path("annotation") / "labels" / f"{name}_{who}.csv"


def write_once(dest: Path, rows: list[dict], writer=None) -> None:
    """Write rows to dest (CSV, columns = keys of the first row), unless dest already
    holds different content: then stop, because samples are never redrawn (rule 7)."""
    tmp = dest.with_suffix(".new")
    (writer or _write_csv)(rows, tmp)
    if dest.exists() and dest.read_bytes() != tmp.read_bytes():
        tmp.unlink()
        raise SystemExit(f"{dest} exists and this draw differs from it. Samples are never "
                         "redrawn (AGENTS.md rule 7); check what changed in the population.")
    tmp.replace(dest)
    print(f"  wrote {dest} ({len(rows)} rows)")


def _write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else [])
        w.writeheader()
        w.writerows(rows)


def save_sample(cfg: Config, name: str, rows: list[dict], label_columns: list[str],
                annotators: list[str]) -> None:
    """Write the manifest and one blank label file per annotator (item ids filled in,
    label columns empty). Label rows are in seeded hash order, not grouped by stratum,
    so the labeler doesn't work through one predicted class at a time. Refuses to
    replace an existing manifest that differs, and never touches an existing label file."""
    write_once(manifest_path(cfg, name), rows, write_manifest)
    for who in annotators:
        lp = label_path(cfg, name, who)
        if lp.exists():
            print(f"  kept existing {lp}")
            continue
        lp.parent.mkdir(parents=True, exist_ok=True)
        with open(lp, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(label_columns)
            ids = sorted((r["item_id"] for r in rows), key=lambda i: _rank(cfg["seed"], i, name))
            w.writerows([i] + [""] * (len(label_columns) - 1) for i in ids)
        print(f"  wrote {lp} (blank)")
