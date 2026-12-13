"""Where the current golden set lives: the highest golden_vN.parquet in evals/golden/."""

from __future__ import annotations

import re
from pathlib import Path

GOLDEN_DIR = Path(__file__).parent / "golden"


def current_golden(directory: Path = GOLDEN_DIR) -> Path:
    files = sorted(
        directory.glob("golden_v*.parquet"),
        key=lambda p: int(m.group(1)) if (m := re.search(r"_v(\d+)", p.stem)) else 0,
    )
    return files[-1] if files else directory / "golden_v1.parquet"
