"""Fetch the Standard Flood Insurance Policy text (44 CFR Part 61, Appendix A) per edition.

    python -m corpus.fetch

Writes into corpus/raw/ (committed, so CI and evals never need the network):
  ecfr_versions.json            every amendment date of Part 61 that eCFR knows (2017 on)
  ecfr/<date>.xml               full Part 61 as in force on each distinct amendment date
  govinfo/<year>.xml            annual CFR edition volume for 2001-2016, Part 61 only
  manifest.json                 URL, SHA-256 and fetch time per file

eCFR rejects uncompressed full-text requests (HTTP 406), so gzip is always requested.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import httpx

RAW = Path(__file__).parent / "raw"
ECFR = "https://www.ecfr.gov/api/versioner/v1"
GOVINFO_YEARS = range(2001, 2017)


def govinfo_url(year: int) -> str:
    # Title 44 is a single volume; Part 61 sits in vol1.
    return f"https://www.govinfo.gov/bulkdata/CFR/{year}/title-44/CFR-{year}-title44-vol1.xml"


def part61_only(xml: str) -> str:
    """Cut the annual-edition volume down to Part 61 (keeps the file small)."""
    for part in re.findall(r"<PART>.*?</PART>", xml, flags=re.S):
        if re.search(r"PART\s+61\s*[—-]", part[:600]):
            return part
    raise ValueError("Part 61 not found in volume")


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, dict[str, str]] = {}
    headers = {"Accept-Encoding": "gzip", "User-Agent": "claims-copilot-corpus/0.1"}
    with httpx.Client(timeout=120, headers=headers, follow_redirects=True) as c:
        r = c.get(f"{ECFR}/versions/title-44.json", params={"part": "61"})
        r.raise_for_status()
        (RAW / "ecfr_versions.json").write_bytes(r.content)
        versions = r.json().get("content_versions", [])
        dates = sorted({v["date"] for v in versions if v.get("part") == "61"})
        # The earliest eCFR date carries the text in force before the first listed change.
        for d in dates:
            url = f"{ECFR}/full/{d}/title-44.xml"
            resp = c.get(url, params={"part": "61"})
            resp.raise_for_status()
            out = RAW / "ecfr" / f"{d}.xml"
            out.parent.mkdir(exist_ok=True)
            out.write_bytes(resp.content)
            manifest[out.relative_to(RAW).as_posix()] = {
                "url": f"{url}?part=61",
                "sha256": sha256(resp.content),
            }
            print("ecfr", d, len(resp.content))
        for y in GOVINFO_YEARS:
            url = govinfo_url(y)
            resp = c.get(url)
            if resp.status_code == 404:
                print("govinfo", y, "missing")
                continue
            resp.raise_for_status()
            text = part61_only(resp.text).encode()
            out = RAW / "govinfo" / f"{y}.xml"
            out.parent.mkdir(exist_ok=True)
            out.write_bytes(text)
            manifest[out.relative_to(RAW).as_posix()] = {"url": url, "sha256": sha256(text)}
            print("govinfo", y, len(text))
    manifest_meta = {"fetched_at": datetime.now(UTC).isoformat(), "files": manifest}
    (RAW / "manifest.json").write_text(json.dumps(manifest_meta, indent=2))


if __name__ == "__main__":
    main()
