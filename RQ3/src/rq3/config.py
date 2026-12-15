from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Config:
    raw: dict[str, Any]

    def __getitem__(self, key: str) -> Any:
        return self.raw[key]

    def path(self, key: str) -> Path:
        """Resolve a `paths:` entry relative to the repo root."""
        p = Path(self.raw["paths"][key])
        return p if p.is_absolute() else ROOT / p


def load(path: Path | None = None) -> Config:
    path = path or ROOT / "config" / "config.yaml"
    with open(path) as f:
        return Config(yaml.safe_load(f))
