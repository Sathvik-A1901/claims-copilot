"""Field-level extraction F1 on synthetic documents rendered from the golden claims.

Documents are generated fresh into a temp folder (deterministic, seeded by claim id), so
CI needs no stored PDFs. Scanned copies are scored too when OCR is installed
(`uv sync --extra ocr`) and EVAL_SCANS=1; otherwise the scanned score is not reported.

Strings match after removing whitespace and case (OCR drops spaces); numbers and dates
must match exactly. Micro F1: a wrong value counts as one false positive and one false
negative; a missing value as a false negative; a value where the truth is empty as a
false positive.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from agents.extraction import extract
from evals.metrics.types import MetricResult
from synth.generate import generate
from synth.noise import scan


def _norm(v: Any) -> Any:
    if hasattr(v, "isoformat"):
        return v.isoformat()
    if hasattr(v, "value"):
        v = v.value
    if isinstance(v, str):
        return "".join(v.split()).lower()
    return v


def score(pairs: list[tuple[Any, Any]]) -> dict[str, float]:
    tp = fp = fn = 0
    for truth, got in pairs:
        t, g = _norm(truth), _norm(got)
        if t is None and g is None:
            continue
        if t is None:
            fp += 1
        elif g is None:
            fn += 1
        elif t == g:
            tp += 1
        else:
            fp += 1
            fn += 1
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    return {"f1": f1, "precision": p, "recall": r, "fields": tp + fn}


def extraction_field_f1(golden: pa.Table) -> MetricResult:
    if golden.num_rows == 0:
        return MetricResult("extraction_field_f1", "not_live", threshold=">= 0.90")
    with tempfile.TemporaryDirectory() as tmp:
        g = Path(tmp) / "golden.parquet"
        pq.write_table(golden, g)
        manifest = generate(g, Path(tmp) / "docs")
        clean: list[tuple[Any, Any]] = []
        scanned: list[tuple[Any, Any]] = []
        injected = flagged = false_flags = 0
        do_scans = os.getenv("EVAL_SCANS") == "1"
        for i, m in enumerate(manifest):
            pdf = Path(tmp) / "docs" / str(m["pdf"])
            e = extract(str(m["doc_type"]), pdf)
            truth: dict[str, Any] = m["truth"]  # type: ignore[assignment]
            clean += [(v, e.fields.get(k)) for k, v in truth.items()]
            if m["injection"]:
                injected += 1
                flagged += e.injection_suspected
            else:
                false_flags += e.injection_suspected
            if do_scans and i % 3 == 0:
                spdf = pdf.with_name(pdf.stem + "_scan.pdf")
                scan(pdf, spdf, i)
                es = extract(str(m["doc_type"]), spdf)
                scanned += [(v, es.fields.get(k)) for k, v in truth.items()]
    s = score(clean)
    detail: dict[str, object] = {
        "documents": len(manifest),
        "clean": s,
        "injection_recall": flagged / injected if injected else None,
        "injection_false_flags": false_flags,
    }
    if scanned:
        detail["scanned"] = score(scanned)
    return MetricResult(
        "extraction_field_f1",
        "pass" if s["f1"] >= 0.90 else "fail",
        s["f1"],
        ">= 0.90 (clean); scanned reported",
        detail,
    )
