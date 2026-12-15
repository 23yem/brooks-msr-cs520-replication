"""S0a: download SpecMine Parquet tables from the Hugging Face mirror.

Skips a table whose local size already matches the remote size, so reruns are free.
"""
from __future__ import annotations

import httpx

from rq3.config import Config

HF_API = "https://huggingface.co/api/datasets/{repo}/tree/main/data"
HF_FILE = "https://huggingface.co/datasets/{repo}/resolve/main/data/{name}.parquet"


def remote_sizes(repo: str) -> dict[str, int]:
    r = httpx.get(HF_API.format(repo=repo), timeout=60, follow_redirects=True)
    r.raise_for_status()
    return {e["path"].rsplit("/", 1)[-1].removesuffix(".parquet"): e["size"] for e in r.json()}


def run(cfg: Config, con=None) -> None:
    repo = cfg["dataset"]["hf_repo"]
    raw = cfg.path("raw")
    raw.mkdir(parents=True, exist_ok=True)
    sizes = remote_sizes(repo)
    for name in cfg["dataset"]["tables"]:
        dest = raw / f"{name}.parquet"
        if name not in sizes:
            print(f"  ! {name}: not in HF mirror, skipped")
            continue
        if dest.exists() and dest.stat().st_size == sizes[name]:
            print(f"  = {name} ({sizes[name] / 1e6:.1f} MB, cached)")
            continue
        tmp = dest.with_suffix(".part")
        with httpx.stream("GET", HF_FILE.format(repo=repo, name=name),
                          timeout=None, follow_redirects=True) as r:
            r.raise_for_status()
            with open(tmp, "wb") as f:
                for chunk in r.iter_bytes(1 << 20):
                    f.write(chunk)
        tmp.replace(dest)
        print(f"  + {name} ({sizes[name] / 1e6:.1f} MB)")
