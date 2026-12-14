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

import httpx

from agents.coverage import ClaimFacts, CoverageAgent, CoverageResult
from corpus.editions import build_editions
from evals.clause_labels import golden_facts
from llm.client import OllamaClient

OUT = Path(__file__).parent / "recordings"
RETRIES = 3


def run_with_retry(
    agent: CoverageAgent, fact: ClaimFacts, retries: int = RETRIES
) -> CoverageResult:
    """Ollama can stall past its timeout on a cold or busy GPU; retry with backoff."""
    for attempt in range(retries + 1):
        try:
            return agent.run(fact)
        except httpx.HTTPError as e:
            if attempt == retries:
                raise
            wait = 5 * 2**attempt
            print(f"  {fact.claim_id}: {type(e).__name__}, retrying in {wait}s", flush=True)
            time.sleep(wait)
    raise AssertionError("unreachable")


def done_ids(path: Path) -> set[str]:
    if not path.exists():
        return set()
    return {str(json.loads(line)["claim_id"]) for line in path.read_text().splitlines() if line}


def record(r: CoverageResult, seconds: float) -> str:
    return json.dumps(
        {
            "claim_id": r.claim_id,
            "edition_id": r.edition_id,
            "model": r.model,
            "candidates": r.candidate_paths(),
            "selected": r.selected,
            "selected_by_issue": r.selected_by_issue,
            "fallback_issues": r.fallback_issues,
            "invalid_citations": r.invalid_citations,
            "rationale": r.rationale,
            "seconds": round(seconds, 2),
        }
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", type=Path, help="recording to write; resumed if it exists")
    args = ap.parse_args()
    llm = OllamaClient(timeout_s=300.0)
    agent = CoverageAgent(build_editions(), llm)
    facts = golden_facts()[: args.limit or None]
    stamp = datetime.now(UTC).strftime("%Y%m%d")
    out = args.out or OUT / f"coverage_{llm.model.replace(':', '-')}_{stamp}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    skip = done_ids(out)
    if skip:
        print(f"resuming {out}: {len(skip)} claims already recorded", flush=True)
    with out.open("a") as f:
        for i, fact in enumerate(facts, 1):
            if fact.claim_id in skip:
                continue
            t0 = time.perf_counter()
            r = run_with_retry(agent, fact)
            f.write(record(r, time.perf_counter() - t0) + "\n")
            f.flush()
            print(
                f"{i}/{len(facts)} {r.claim_id} selected={r.selected} "
                f"invalid={r.invalid_citations} fallback={r.fallback_issues}",
                flush=True,
            )
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
