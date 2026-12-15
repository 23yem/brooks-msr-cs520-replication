"""Seeded, stratified sampling for every human-validation set.

Every draw writes a manifest CSV (annotation/samples/<name>.csv) with the seed,
stratum, and inclusion probability, so a sample can be reproduced exactly and
reweighted to the population. We never hand-pick or redraw a sample.
"""
from __future__ import annotations

import csv
import hashlib
import math
from collections import defaultdict
from collections.abc import Hashable, Iterable, Sequence
from pathlib import Path


def _rank(seed: int, item_id: str, salt: str = "") -> str:
    # Hash-based order: stable across machines and Python versions, and adding
    # new population rows never reshuffles existing ones. `salt` (the set name) gives
    # each validation set its own order: without it, two sets over the same ids pick
    # the same top-ranked items (D15).
    key = f"{seed}:{salt}:{item_id}" if salt else f"{seed}:{item_id}"
    return hashlib.sha256(key.encode()).hexdigest()


def allocate(sizes: dict[Hashable, int], n_total: int, floor: int = 0) -> dict[Hashable, int]:
    """Per-stratum sample sizes summing to min(n_total, population) (D15).

    Every stratum gets at least min(floor, its size). The rest is proportional to
    stratum size, by largest remainder, among strata the floor doesn't bind. If the
    floors alone exceed n_total, they still apply (the floor wins over the total)."""
    n_total = min(n_total, sum(sizes.values()))
    fixed: dict[Hashable, int] = {}
    while True:
        free = {s: k for s, k in sizes.items() if s not in fixed}
        left = n_total - sum(fixed.values())
        pop = sum(free.values())
        share = {s: left * k / pop for s, k in free.items()} if pop else {}
        low = {s for s, q in share.items() if q < min(floor, sizes[s]) or q > sizes[s]}
        if not low:
            break
        for s in low:
            fixed[s] = min(floor, sizes[s]) if share[s] < min(floor, sizes[s]) else sizes[s]
    alloc = {s: math.floor(q) for s, q in share.items()}
    by_remainder = sorted(share, key=lambda s: (-(share[s] - alloc[s]), str(s)))
    for s in by_remainder[: max(0, left - sum(alloc.values()))]:
        alloc[s] += 1
    return {**alloc, **fixed}


def stratified_sample(
    items: Iterable[tuple[str, Hashable]],
    n_total: int,
    seed: int,
    min_per_stratum: int = 0,
    salt: str = "",
) -> list[dict]:
    """items: (item_id, stratum). Proportional allocation with a floor per stratum
    (oversampling rare strata), exactly n_total items in all (see allocate). Returns
    rows with an inclusion probability for reweighting: weight = 1 / p_incl."""
    by_stratum: dict[Hashable, list[str]] = defaultdict(list)
    for item_id, stratum in items:
        by_stratum[stratum].append(item_id)
    pop = sum(len(v) for v in by_stratum.values())
    if pop == 0:
        return []

    alloc = allocate({s: len(ids) for s, ids in by_stratum.items()}, n_total, min_per_stratum)
    out = []
    for s, ids in sorted(by_stratum.items(), key=lambda kv: str(kv[0])):
        chosen = sorted(ids, key=lambda i: _rank(seed, i, salt))[: alloc[s]]
        p = alloc[s] / len(ids)
        out += [{"item_id": i, "stratum": s, "p_incl": p, "seed": seed} for i in chosen]
    return out


def simple_random_sample(ids: Sequence[str], n: int, seed: int, salt: str = "") -> list[dict]:
    return stratified_sample(((i, "all") for i in ids), n, seed, salt=salt)


def write_manifest(rows: list[dict], path: Path) -> None:
    """Columns: item_id, stratum, p_incl, seed, then any extra keys the rows carry
    (e.g. a URL for the labeler)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    base = ["item_id", "stratum", "p_incl", "seed"]
    extra = [k for k in (rows[0] if rows else {}) if k not in base]
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=base + extra)
        w.writeheader()
        w.writerows(rows)


def standardized_mean_difference(sample: Sequence[float], population: Sequence[float]) -> float:
    """Balance check: |mean_s - mean_p| / pooled SD. Gate: < 0.1."""
    def mean_var(xs):
        m = sum(xs) / len(xs)
        return m, sum((x - m) ** 2 for x in xs) / max(len(xs) - 1, 1)

    ms, vs = mean_var(sample)
    mp, vp = mean_var(population)
    sd = math.sqrt((vs + vp) / 2)
    return 0.0 if sd == 0 else abs(ms - mp) / sd
