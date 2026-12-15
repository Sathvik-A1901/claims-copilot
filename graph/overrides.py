"""Reviewer decisions are written back as eval data: each override (a reviewer choosing
differently from the system) becomes a labelled case for the refer/escalation metrics."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Protocol

DEFAULT_PATH = Path(__file__).parents[1] / "evals" / "overrides" / "overrides.jsonl"


class OverrideSink(Protocol):
    def write(self, record: dict[str, Any]) -> None: ...


class JsonlOverrides:
    def __init__(self, path: Path = DEFAULT_PATH) -> None:
        self.path = path

    def write(self, record: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as f:
            f.write(json.dumps(record, default=str) + "\n")

    def read(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        return [json.loads(x) for x in self.path.read_text().splitlines() if x.strip()]
