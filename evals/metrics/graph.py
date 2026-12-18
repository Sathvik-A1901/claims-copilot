"""Week 5 metrics: how often a claim goes straight through, and whether the gate sends
the right claims to a person.

Every golden claim's synthetic documents run through the full graph (no LLM, in-memory
checkpoints). A claim "needs a person" when the automatic decision would be wrong
against the real outcome (PAY on an unpaid claim, or not PAY on a paid one) or when a
prompt injection was planted in its documents. Escalation precision is the share of
paused claims that needed a person; recall is the share of those claims that paused.

Recall gates against evals/baselines.json (no drop > 2pt on the same golden set): a
missed escalation is the expensive mistake, a claim paid without a person seeing it.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
from langgraph.checkpoint.memory import InMemorySaver

from corpus.editions import build_editions
from evals.metrics.adjudication import MAX_DROP, _baseline
from evals.metrics.types import MetricResult
from graph.build import Deps, make_graph, thread_config
from synth.generate import generate


def _run(golden: pa.Table) -> list[dict[str, Any]]:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "golden.parquet"
        pq.write_table(golden, path)
        manifest = generate(path, Path(tmp) / "docs")
        docs: dict[str, dict[str, str]] = {}
        planted: set[str] = set()
        for m in manifest:
            cid = str(m["claim_id"])
            docs.setdefault(cid, {})[str(m["doc_type"])] = str(Path(tmp) / "docs" / str(m["pdf"]))
            if m["injection"]:
                planted.add(cid)
        graph = make_graph(Deps(build_editions()), InMemorySaver())
        outcome = {str(r["id"]): r.get("outcome") for r in golden.to_pylist()}
        out = []
        for cid, d in docs.items():
            s = graph.invoke({"claim_id": cid, "documents": d}, thread_config(cid))
            decision = s["adjudication"]["decision"]
            paid = outcome[cid] == "PAID"
            out.append(
                {
                    "claim_id": cid,
                    "paused": "__interrupt__" in s,
                    "needs_person": (decision == "PAY") != paid or cid in planted,
                    "reasons": s["review_reasons"],
                }
            )
        return out


_CACHE: dict[str, list[dict[str, Any]]] = {}


def _results(golden: pa.Table) -> list[dict[str, Any]]:
    """Both metrics share one run of the graph per golden set."""
    key = ",".join(sorted(str(x) for x in golden.column("id").to_pylist()))
    if key not in _CACHE:
        _CACHE[key] = _run(golden)
    return _CACHE[key]


def straight_through_rate(golden: pa.Table) -> MetricResult:
    if golden.num_rows == 0:
        return MetricResult("straight_through_rate", "not_live", threshold="report")
    res = _results(golden)
    reasons: dict[str, int] = {}
    for r in res:
        for why in r["reasons"]:
            k = why.split(":")[0]
            reasons[k] = reasons.get(k, 0) + 1
    auto = sum(not r["paused"] for r in res)
    return MetricResult(
        "straight_through_rate",
        "report",
        auto / len(res),
        "report",
        {"claims": len(res), "straight_through": auto, "review_reasons": reasons},
    )


def escalation_precision_recall(golden: pa.Table) -> MetricResult:
    if golden.num_rows == 0:
        return MetricResult("escalation_precision_recall", "not_live", threshold="report")
    res = _results(golden)
    paused = [r for r in res if r["paused"]]
    needed = [r for r in res if r["needs_person"]]
    tp = sum(r["needs_person"] for r in paused)
    precision = tp / len(paused) if paused else 0.0
    recall = tp / len(needed) if needed else 1.0
    name = "escalation_precision_recall"
    base = _baseline("escalation_recall", golden.to_pylist())
    detail = {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "paused": len(paused),
        "needed_person": len(needed),
        "missed": len(needed) - tp,
        "baseline_recall": base,
    }
    if base is None:
        return MetricResult(name, "report", recall, "report (value = recall)", detail)
    return MetricResult(
        name,
        "pass" if recall >= base - MAX_DROP else "fail",
        recall,
        f"recall >= {base - MAX_DROP:.4f}",
        detail,
    )
