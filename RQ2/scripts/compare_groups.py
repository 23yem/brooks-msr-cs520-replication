"""Compare wrong-pick rates between groups using Fisher's exact test.

Usage: python scripts/compare_groups.py
Reads results/<A|B|C>_codex.csv and prints pairwise Fisher's exact test results.
Requires: scipy
"""
import csv, pathlib
from itertools import combinations
from scipy.stats import fisher_exact

ROOT = pathlib.Path(__file__).resolve().parent.parent

def load(path):
    rows = list(csv.DictReader(open(path)))
    wrong = sum(1 for r in rows if r["outcome"] == "wrong")
    total = len(rows)
    return wrong, total - wrong  # (wrong, non-wrong)

groups = {
    "A": ROOT / "results/A_codex.csv",
    "B": ROOT / "results/B_codex.csv",
    "C": ROOT / "results/C_codex.csv",
}

counts = {g: load(p) for g, p in groups.items()}
print("Wrong-pick counts (Codex):")
for g, (wrong, non_wrong) in counts.items():
    print(f"  Group {g}: {wrong} wrong / {wrong + non_wrong} trials")

print("\nPairwise Fisher's exact test (wrong vs non-wrong):")
for g1, g2 in combinations(counts, 2):
    w1, nw1 = counts[g1]
    w2, nw2 = counts[g2]
    _, p = fisher_exact([[w1, nw1], [w2, nw2]])
    sig = "< 0.001" if p < 0.001 else f"= {p:.3f}"
    print(f"  {g1} vs {g2}: p {sig}")
