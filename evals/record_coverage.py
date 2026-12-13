"""Run the coverage agent with the LLM over the golden set and record its outputs.

    python -m evals.record_coverage [--limit N]

Needs Ollama running with LLM_MODEL (default llama3.2). Writes
evals/recordings/coverage_<model>_<date>.jsonl, which the CI eval suite scores without
calling any model.
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path

from agents.coverage import CoverageAgent
from corpus.editions import build_editions
from evals.clause_labels import golden_facts
from llm.client import OllamaClient

OUT = Path(__file__).parent / "recordings"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    llm = OllamaClient()
    agent = CoverageAgent(build_editions(), llm)
    facts = golden_facts()[: args.limit or None]
    stamp = datetime.now(UTC).strftime("%Y%m%d")
    out = OUT / f"coverage_{llm.model.replace(':', '-')}_{stamp}.jsonl"
    OUT.mkdir(exist_ok=True)
    with out.open("w") as f:
        for i, fact in enumerate(facts, 1):
            t0 = time.perf_counter()
            r = agent.run(fact)
            f.write(
                json.dumps(
                    {
                        "claim_id": r.claim_id,
                        "edition_id": r.edition_id,
                        "model": r.model,
                        "candidates": r.candidate_paths(),
                        "selected": r.selected,
                        "invalid_citations": r.invalid_citations,
                        "rationale": r.rationale,
                        "seconds": round(time.perf_counter() - t0, 2),
                    }
                )
                + "\n"
            )
            print(
                f"{i}/{len(facts)} {r.claim_id} selected={r.selected} "
                f"invalid={r.invalid_citations}",
                flush=True,
            )
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
