"""Generate the synthetic document set for a golden set.

    python -m synth.generate --out data/synth

For each claim: three PDFs (declarations, adjuster report, proof of loss) in a layout
picked by seed, plus truth.json with the exact field values, layout and injection flag.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path

import pyarrow.parquet as pq

from evals.paths import current_golden
from synth.build import documents
from synth.render import INJECTIONS, LAYOUTS, render

INJECTION_RATE = 0.08


def generate(golden: Path, out: Path, limit: int = 0) -> list[dict[str, object]]:
    rows = pq.read_table(golden).to_pylist()[: limit or None]
    manifest = []
    for row in rows:
        cid = str(row["id"])
        seed = int(hashlib.sha256(cid.encode()).hexdigest()[:8], 16)
        rng = random.Random(seed)
        dec, adj, pol = documents(row)
        for i, (doc_type, model) in enumerate(
            (("declarations", dec), ("adjuster_report", adj), ("proof_of_loss", pol))
        ):
            layout = rng.choice(LAYOUTS)
            inj = (
                rng.choice(INJECTIONS)
                if doc_type == "adjuster_report" and rng.random() < INJECTION_RATE
                else None
            )
            pdf = out / cid / f"{doc_type}.pdf"
            render(doc_type, model, layout, pdf, seed + i, inj)
            manifest.append(
                {
                    "claim_id": cid,
                    "doc_type": doc_type,
                    "layout": layout,
                    "injection": inj is not None,
                    "pdf": str(pdf.relative_to(out)),
                    "truth": json.loads(model.model_dump_json()),
                }
            )
    (out / "truth.jsonl").write_text("\n".join(json.dumps(m) for m in manifest) + "\n")
    return manifest


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("data/synth"))
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    m = generate(current_golden(), args.out, args.limit)
    print(f"wrote {len(m)} documents to {args.out}")


if __name__ == "__main__":
    main()
