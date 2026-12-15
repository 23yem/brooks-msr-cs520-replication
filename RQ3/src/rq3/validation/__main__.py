"""`python -m rq3.validation draw <SET>`: draw a validation sample (read-only on the DB)."""
from __future__ import annotations

import argparse
import importlib

import duckdb

from rq3 import config

SETS = {
    "V1": "v1_links",
    "V2": "v2_agents",
    "V3": "v3_detail",
    "V4": "v4_fixes",
    "V5": "v5_recall",
}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="rq3.validation")
    ap.add_argument("action", choices=["draw"])
    ap.add_argument("set", choices=SETS)
    args = ap.parse_args(argv)
    cfg = config.load()
    mod = importlib.import_module(f"rq3.validation.{SETS[args.set]}")
    con = duckdb.connect(str(cfg.path("db")), read_only=True)
    try:
        getattr(mod, args.action)(cfg, con)
    finally:
        con.close()


if __name__ == "__main__":
    main()
