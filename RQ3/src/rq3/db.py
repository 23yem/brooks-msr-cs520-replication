"""DuckDB access. Raw Parquet is exposed as views named raw_<table>; stages
write real tables. The `funnel` table records row counts at every filter step
so the paper's attrition table comes straight from the database."""
from __future__ import annotations

from pathlib import Path

import duckdb

from rq3.config import Config


def connect(cfg: Config, db_path: Path | None = None) -> duckdb.DuckDBPyConnection:
    db_path = db_path or cfg.path("db")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))
    register_raw(con, cfg.path("raw"))
    con.execute(
        """create table if not exists funnel(
             stage varchar, step int, label varchar, n_prs bigint, n_repos bigint,
             recorded_at timestamp default current_timestamp)"""
    )
    return con


def register_raw(con: duckdb.DuckDBPyConnection, raw_dir: Path) -> list[str]:
    names = []
    for f in sorted(raw_dir.glob("*.parquet")):
        name = f"raw_{f.stem}"
        con.execute(f"create or replace view {name} as select * from read_parquet('{f}')")
        names.append(name)
    return names


def replace_table(con: duckdb.DuckDBPyConnection, name: str, select_sql: str) -> int:
    con.execute(f"create or replace table {name} as {select_sql}")
    return con.execute(f"select count(*) from {name}").fetchone()[0]


def record_funnel(
    con: duckdb.DuckDBPyConnection, stage: str, steps: list[tuple[str, str]]
) -> list[tuple]:
    """steps: (label, SQL returning one row (n_prs, n_repos)). Replaces this stage's rows."""
    con.execute("delete from funnel where stage = ?", [stage])
    out = []
    for i, (label, sql) in enumerate(steps):
        n_prs, n_repos = con.execute(sql).fetchone()
        con.execute(
            "insert into funnel(stage, step, label, n_prs, n_repos) values (?,?,?,?,?)",
            [stage, i, label, n_prs, n_repos],
        )
        out.append((label, n_prs, n_repos))
    return out
