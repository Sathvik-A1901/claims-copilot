"""Download the NfipClaims v3 Parquet file and write a manifest entry.

Run where fema.gov is reachable (your machine or the deploy VM):

    python -m ingest.download
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx

from ingest.config import CLAIMS_DATASET, CLAIMS_PARQUET_URL, DATASETS_API, Settings


def dataset_metadata(client: httpx.Client, name: str) -> dict[str, object]:
    resp = client.get(DATASETS_API, params={"$filter": f"name eq '{name}'"})
    resp.raise_for_status()
    rows = resp.json().get("DataSets", [])
    if not rows:
        raise RuntimeError(f"OpenFEMA catalog has no dataset named {name!r}")
    # Highest version wins if several are listed.
    return max(rows, key=lambda r: int(r.get("version", 0)))


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, dest: Path, client: httpx.Client) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with client.stream("GET", url) as resp:
        resp.raise_for_status()
        with tmp.open("wb") as f:
            for chunk in resp.iter_bytes(1 << 20):
                f.write(chunk)
    tmp.replace(dest)


def main() -> None:
    settings = Settings()
    dest = settings.claims_parquet
    with httpx.Client(timeout=httpx.Timeout(60.0, read=600.0), follow_redirects=True) as client:
        meta = dataset_metadata(client, CLAIMS_DATASET)
        download(CLAIMS_PARQUET_URL, dest, client)
    entry = {
        "file": str(dest),
        "bytes": dest.stat().st_size,
        "sha256": sha256_of(dest),
        "source": CLAIMS_PARQUET_URL,
        "downloaded_at": datetime.now(UTC).isoformat(),
        "dataset_version": meta.get("version"),
        "last_data_set_refresh": meta.get("lastDataSetRefresh"),
    }
    manifest = dest.parent / "manifest.json"
    manifest.write_text(json.dumps(entry, indent=2))
    print(json.dumps(entry, indent=2))


if __name__ == "__main__":
    main()
