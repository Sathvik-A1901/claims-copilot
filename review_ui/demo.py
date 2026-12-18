"""One-command local demo: no Docker, no Postgres.

    uv run python -m review_ui.demo [--claims 40] [--llm] [--port 8000]

Renders synthetic claim documents for golden claims, runs every claim through the claim
graph (in-memory checkpoints), then serves the review queue and opens it in a browser.
Claims the gate paused wait for you; decide them on their claim page. --llm adds the
llama3.2 adjudication step through Ollama (OLLAMA_BASE_URL, default localhost:11434).
"""

from __future__ import annotations

import argparse
import tempfile
import threading
import webbrowser
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import uvicorn
from langgraph.checkpoint.memory import InMemorySaver

from corpus.editions import Edition, build_editions
from evals.paths import current_golden
from graph.build import Deps, make_graph, thread_config
from graph.overrides import JsonlOverrides
from review_ui.app import create_app
from synth.generate import generate


def seed(n: int, llm: bool, workdir: Path) -> tuple[Any, Counter[str], list[Edition]]:
    client = None
    if llm:
        from llm.client import OllamaClient

        client = OllamaClient(timeout_s=300.0)
    deps = Deps(build_editions(), llm=client, overrides=JsonlOverrides(workdir / "overrides.jsonl"))
    graph = make_graph(deps, InMemorySaver())
    docs: dict[str, dict[str, str]] = {}
    for m in generate(current_golden(), workdir / "docs", limit=n):
        docs.setdefault(str(m["claim_id"]), {})[str(m["doc_type"])] = str(
            workdir / "docs" / str(m["pdf"])
        )
    tally: Counter[str] = Counter()
    for i, (cid, d) in enumerate(docs.items(), 1):
        out = graph.invoke({"claim_id": cid, "documents": d}, thread_config(cid))
        status = "paused for review" if "__interrupt__" in out else out["final"]["decision"]
        tally[status] += 1
        print(f"  {i}/{len(docs)} claim {cid}: {status}", flush=True)
    return graph, tally, deps.editions


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--claims", type=int, default=40)
    ap.add_argument("--llm", action="store_true", help="use llama3.2 through Ollama")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args(argv)
    workdir = Path(tempfile.mkdtemp(prefix="claims-copilot-demo-"))
    print(f"Running {args.claims} golden claims through the graph (documents in {workdir})")
    graph, tally, editions = seed(args.claims, args.llm, workdir)
    print(f"Done: {dict(tally)}")

    @contextmanager
    def factory() -> Iterator[Any]:
        yield graph

    url = f"http://127.0.0.1:{args.port}/"
    print(f"Review queue: {url}  (Ctrl+C to stop)")
    if not args.no_browser:
        threading.Timer(1.5, webbrowser.open, [url]).start()
    uvicorn.run(
        create_app(factory, editions), host="127.0.0.1", port=args.port, log_level="warning"
    )


if __name__ == "__main__":
    main()
