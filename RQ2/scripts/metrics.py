"""pass@k / pass^k with 95% bootstrap CI on pass@1 from a results CSV. Usage: metrics.py RESULTS_CSV"""
import csv, sys
from math import comb
from collections import defaultdict

try:
    import numpy as np
    def bootstrap_ci(cluster_list, n, n_boot=1000, seed=42):
        rng = np.random.default_rng(seed)
        def at1(cl): return sum(1-comb(n-sum(v[:n]),1)/comb(n,1) for grp in cl for v in grp)/sum(len(grp) for grp in cl)
        boot = [at1([cluster_list[i] for i in rng.integers(0,len(cluster_list),len(cluster_list))]) for _ in range(n_boot)]
        return float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False

by = defaultdict(list)
cluster_of = {}
for r in csv.DictReader(open(sys.argv[1])):
    by[r["id"]].append(r["outcome"] == "correct")
    cluster_of[r["id"]] = r["cluster"]

clusters = defaultdict(list)
for tid, outcomes in by.items():
    clusters[cluster_of[tid]].append(outcomes)
cluster_list = list(clusters.values())
n = min(len(v) for v in by.values())
print(f"{len(by)} tasks, {len(cluster_list)} clusters, n={n} trials each")

def pass_at(c, n, k): return 1 - comb(n - c, k) / comb(n, k)
def pass_hat(c, n, k): return comb(c, k) / comb(n, k)

ci = bootstrap_ci(cluster_list, n) if HAS_NUMPY else None

for k in range(1, n + 1):
    tasks = [(sum(v[:n]), n) for grp in cluster_list for v in grp]
    at  = sum(pass_at( c, n, k) for c, _ in tasks) / len(tasks)
    hat = sum(pass_hat(c, n, k) for c, _ in tasks) / len(tasks)
    if k == 1 and ci:
        print(f"k={k}: pass@k={at:.3f} [{ci[0]:.3f},{ci[1]:.3f}]  pass^k={hat:.3f}")
    else:
        print(f"k={k}: pass@k={at:.3f}  pass^k={hat:.3f}")
