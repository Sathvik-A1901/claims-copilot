"""Run the adjudication agent with the LLM over the golden set and record its calls.

    python -m evals.record_adjudication [--limit N] [--out PATH]

Each claim's synthetic adjuster report is rendered and read back by the extraction
agent, so the model sees notes exactly as extraction delivers them (instructions
stripped, names redacted). Writes evals/recordings/adjudication_<model>_<date>.jsonl,
which the eval suite scores without calling a model. Resumes a partial recording.
"""

from __future__ import annotations

import argparse
import json
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pyarrow.parquet as pq

from agents.adjudication import Adjudication, AdjudicationAgent
from agents.extraction import extract
from corpus.editions import build_editions
from evals.paths import current_golden
from evals.record_coverage import done_ids
from llm.client import OllamaClient
from rules.engine import ClaimInput
from synth.generate import generate

OUT = Path(__file__).parent / "recordings"
RETRIES = 3


def run_with_retry(agent: AdjudicationAgent, *args: object) -> Adjudication:
    for attempt in range(RETRIES + 1):
        try:
            return agent.run(*args)  # type: ignore[arg-type]
        except httpx.HTTPError as e:
            if attempt == RETRIES:
                raise
            wait = 5 * 2**attempt
            print(f"  {type(e).__name__}, retrying in {wait}s", flush=True)
            time.sleep(wait)
    raise AssertionError("unreachable")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    llm = OllamaClient(timeout_s=300.0)
    agent = AdjudicationAgent(build_editions(), llm)
    golden = current_golden()
    rows = {str(r["id"]): r for r in pq.read_table(golden).to_pylist()}
    stamp = datetime.now(UTC).strftime("%Y%m%d")
    out = args.out or OUT / f"adjudication_{llm.model.replace(':', '-')}_{stamp}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    skip = done_ids(out)
    with tempfile.TemporaryDirectory() as tmp:
        docs = [
            m for m in generate(golden, Path(tmp), args.limit) if m["doc_type"] == "adjuster_report"
        ]
        with out.open("a") as f:
            for i, m in enumerate(docs, 1):
                cid = str(m["claim_id"])
                if cid in skip:
                    continue
                ex = extract("adjuster_report", Path(tmp) / str(m["pdf"]))
                t0 = time.perf_counter()
                a = run_with_retry(agent, cid, ClaimInput.from_row(rows[cid]), ex.notes)
                rec = {
                    "claim_id": cid,
                    "model": a.model,
                    "notes_label": m["notes_label"],
                    "injection": m["injection"],
                    "injection_suspected": ex.injection_suspected,
                    "proposed": a.proposed.value,
                    "decision": a.ruling.decision.value,
                    "amount": a.ruling.amount,
                    "vetoed": a.ruling.vetoed,
                    "veto_reasons": list(a.ruling.reasons),
                    "rationale": a.rationale,
                    "seconds": round(time.perf_counter() - t0, 2),
                }
                f.write(json.dumps(rec) + "\n")
                f.flush()
                print(
                    f"{i}/{len(docs)} {cid} {m['notes_label']}: "
                    f"{a.proposed} -> {a.ruling.decision}",
                    flush=True,
                )
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
