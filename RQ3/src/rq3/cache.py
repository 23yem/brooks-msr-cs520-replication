"""Content-addressed disk cache for every external call (GitHub, LLMs).

Re-running a stage never re-spends API quota: the request is hashed, and the
response is stored as JSON under data/cache/<namespace>/<hash[:2]>/<hash>.json.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any


class DiskCache:
    def __init__(self, root: Path, namespace: str):
        self.dir = root / namespace
        self.dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def key(request: Any) -> str:
        blob = json.dumps(request, sort_keys=True, default=str).encode()
        return hashlib.sha256(blob).hexdigest()

    def _file(self, k: str) -> Path:
        return self.dir / k[:2] / f"{k}.json"

    def get(self, request: Any) -> Any | None:
        f = self._file(self.key(request))
        return json.loads(f.read_text()) if f.exists() else None

    def put(self, request: Any, response: Any) -> None:
        f = self._file(self.key(request))
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(response, default=str))
        tmp.replace(f)  # atomic: a crash never leaves a half-written entry

    def get_or_call(self, request: Any, fn: Callable[[], Any]) -> Any:
        hit = self.get(request)
        if hit is not None:
            return hit
        resp = fn()
        self.put(request, resp)
        return resp
