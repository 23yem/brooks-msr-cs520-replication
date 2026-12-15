"""`python -m rq3 <stage>`: run one pipeline stage against data/rq3.duckdb."""
from __future__ import annotations

import argparse
import importlib
import time

from rq3 import config, db

STAGES = {
    "download": "s0_download",
    "profile": "s0_profile",
    "filter": "s1_filter",
    "link": "s2_link",
    "mine": "s3_mine",
    "agent": "s4_agent",
    "spectext": "s5_spec_text",
    "score": "s5_score",
    "fixes": "s6_fixes",
    "baseline": "s7_baseline",
    "controls": "s7_controls",
    "compare": "s7_compare",
    "frame": "s7_frame",
}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="rq3")
    ap.add_argument("stage", choices=STAGES)
    ap.add_argument("--config", default=None)
    args = ap.parse_args(argv)

    cfg = config.load(args.config)
    mod = importlib.import_module(f"rq3.stages.{STAGES[args.stage]}")
    con = None if args.stage == "download" else db.connect(cfg)
    t = time.time()
    print(f"[{args.stage}]")
    mod.run(cfg, con)
    print(f"[{args.stage}] done in {time.time() - t:.1f}s")
    if con is not None:
        con.close()


if __name__ == "__main__":
    main()
