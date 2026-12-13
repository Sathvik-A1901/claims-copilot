"""Summarise the fetched corpus: editions, sources and clause paths per form.

python -m corpus.report
"""

from __future__ import annotations

from corpus.editions import RAW, build_editions, write_index
from ingest.derive import PolicyForm


def main() -> None:
    editions = build_editions()
    write_index(editions, RAW.parent / "editions.json")
    for e in editions:
        print(
            f"\n== edition {e.edition_id}  ({len(e.sources)} snapshots: "
            f"{e.sources[0]} .. {e.sources[-1]})"
        )
        for form in PolicyForm:
            cl = e.for_form(form)
            print(f"  {form.value:<17} {len(cl):>3} clauses: {', '.join(c.path for c in cl)}")


if __name__ == "__main__":
    main()
