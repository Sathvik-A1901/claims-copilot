# Claims Copilot

**Multi-agent adjudication for NFIP flood insurance claims.** Three claim documents go in.
Out comes a pay or deny decision with the amount and the policy clauses behind it. The
system settles routine claims on its own and sends the rest to an adjuster, with the reason.

LangGraph · Postgres checkpoints · deterministic rules engine · llama3.2 (Ollama) · HTMX review UI · MCP server

> Design rule: **agents read and propose, code decides the money, and a person signs off on anything uncertain.**
> A model can never raise an amount or pay a claim the policy doesn't cover.

![Review queue](docs/images/review-queue.png)

## Try it in one command

No Docker or database needed. This renders documents for 40 real claims, runs each one
through the graph, and opens the review queue at http://127.0.0.1:8000.

```bash
uv sync
uv run python -m review_ui.demo            # add --llm to use llama3.2 through Ollama
```

Typical run: 40 claims, 20 decided automatically, 20 waiting for a person.

## How a claim flows

```mermaid
flowchart LR
    D[3 PDFs<br/>declarations, adjuster report,<br/>proof of loss] --> E[Extract]
    E --> C[Check]
    C --> A[Adjudicate]
    A --> G{Gate}
    G -->|clear| F[Finalize<br/>ledger]
    G -->|needs a person| R[Review UI]
    R --> F
```

| Step | What it does | Code |
| --- | --- | --- |
| **Extract** | Reads each PDF (OCR for scans), returns typed fields with a confidence each. Strips instruction-like text and flags possible prompt injection. | `agents/extraction.py`, `agents/sanitize.py` |
| **Check** | Cross-checks the three documents and builds the facts the engine needs. | `graph/build.py` |
| **Adjudicate** | Finds the governing clauses in the SFIP edition in force on the date of loss. The rules engine computes the payment; the agent proposes PAY, DENY or REFER; the engine can veto. | `agents/coverage.py`, `rules/`, `agents/adjudication.py` |
| **Gate** | Pays straight through, or pauses the claim and says why: low confidence, prompt injection, adjuster notes that contradict the payment, or an amount over $200,000. | `agents/red_flags.py`, `graph/build.py` |
| **Review** | The claim waits (checkpointed in Postgres, survives restarts) until an adjuster decides. Overrides are saved as eval data. | `review_ui/` |
| **Finalize** | Records the decision under an idempotency key, so a retried claim is never paid twice. | `graph/ledger.py` |

`rules/` imports nothing from `agents/`, `graph/` or `llm/` and never calls a model. CI fails if that changes.

## Use cases

1. **Pay routine claims automatically.** Covered loss, clean documents, under the limit: paid with a full calculation and citations.
2. **Catch what the numbers can't show.** The adjuster wrote "roof leak, no surface flooding"? The amounts look payable, but it isn't a flood under the policy. The claim goes to a person.
3. **Resist document tampering.** A PDF that tries to instruct the model is flagged and routed to review; document text never gets authority over tools.
4. **Give the adjuster everything on one page.** Why it paused, what to check, the engine's arithmetic, and the exact policy text side by side.
5. **Use the policy and engine from any AI client.** The MCP server exposes clause search and the settlement calculator to Claude Desktop, IDEs and other agents.

## Examples

Real output from claims in the golden set (documents are synthetic, built from the real claim rows).

**Paid automatically**

```text
claim 10661737  ->  PAY $175,000.00  by auto  (recorded, idempotency key 344556ac…)
```

**Paused: notes contradict the payment**

```text
claim 11295922  ->  paused for review
  system would:  PAY $74,000.00   (contents $75,000 - $1,000 deductible)
  cites:         III.B Coverage B, VI Deductibles
  reasons:       water not from a flood ('Roof leak');
                 no general condition of flooding ('No surface flooding')
```

The adjuster sees this:

![Claim review page](docs/images/review-claim.png)

**Paused: large payment plus open questions**

```text
claim 11510712  ->  paused: PAY $350,000.00 is above the $200,000 auto-pay limit;
                    notes leave the claim unresolved ('disputes')
```

**Run one claim yourself, then resume it after review**

```bash
uv run python -m graph.run start CLAIM_ID --docs path/to/claim/
uv run python -m graph.run resume CLAIM_ID --decision PAY --reviewer you
```

## Results

Measured by `make eval` on 280 frozen golden claims (`evals/golden/golden_v2.parquet`),
stratified by policy form, size and outcome. Full output in [`scorecard.json`](scorecard.json);
CI blocks a PR that drops a gated metric.

| What we measure | Result | What it means |
| --- | --- | --- |
| Escalation recall | **98.7%** (74 of 75) | Claims that needed a person and got one |
| Escalation precision | **81.3%** | Paused claims that really needed a person |
| Straight-through rate | **67.5%** | Claims decided with no human touch |
| Hallucinated citations | **0** of 1,518 | Every clause the model cited exists in the right edition |
| Clause recall@5 | **99.4%** | Governing clause is in the top 5 retrieved |
| Extraction F1 (clean PDFs) | **1.00** over 840 docs | Prompt-injection recall 1.00, 0 false flags |
| Rules engine vs FEMA payout | **90.2%** within 10% | On 143 paid claims; 100 match to the dollar |
| Decision agreement (rules only) | **78.2%** | Ceiling without narratives is 80% |
| Decision agreement with notes (llama3.2) | **83.9%** | Model reads the adjuster narrative |

Caveats, stated plainly:

- These are pre-production numbers and will change once the system runs on live traffic.
- Adjuster notes in the golden set are templated, so escalation recall is an upper bound.
- Clause labels are not hand-verified yet; recall@5 becomes a gate once 50 are verified.
- Latency and cost per claim go live with the deployment.

## Data

| Source | Status |
| --- | --- |
| [OpenFEMA NfipClaims v3](https://www.fema.gov/openfema-data-page/nfip-redacted-claims-v3), 2.7M claims | Real, redacted at source |
| SFIP policy text (44 CFR Part 61 App. A), 28 snapshots to 7 editions, 2001 to 2024 | Real, unmodified |
| Declarations pages, adjuster reports, proofs of loss | Generated from real claim rows |

FEMA's data has no "deny" or "refer" field, so outcomes are derived from payout amounts
(`ingest/derive.py`). Details in [`docs/data_manifest.md`](docs/data_manifest.md) and
[`docs/claims_codes.md`](docs/claims_codes.md).

## Full setup

```bash
cp .env.example .env
uv sync
make up          # Postgres (pgvector) + Redis
make download    # NfipClaims v3 from OpenFEMA (~108 MB)
make load        # load into Postgres
make golden      # freeze the 280-claim golden set
make eval        # run the eval suite, write scorecard.json
make check       # lint, types, import contract, tests
make review      # review UI on http://localhost:8000
make mcp         # MCP server over stdio (or: python -m mcp_server.server --http 8001)
```

MCP tools (all read-only): `search_policy`, `get_clause`, `settle_claim` (calculator, records nothing), `claim_status`.

## Repo map

```text
agents/      extraction, coverage, adjudication, red flags, sanitizing
rules/       deterministic engine: limits, deductibles, proration, veto
graph/       LangGraph claim graph, checkpoints, ledger, overrides
corpus/      SFIP editions and BM25 clause search
review_ui/   FastAPI + HTMX adjuster UI, one-command demo
mcp_server/  MCP tools over the corpus and engine
evals/       golden set, metrics, recorded LLM runs, baselines
synth/       synthetic claim documents from real rows
ingest/      OpenFEMA download and Postgres load
```

Not for real claim decisions: this is a demonstration of the engineering around an agentic workflow.
