"""Payment ledger with idempotency keys: recording the same decision twice is a no-op,
so a retried or resumed graph never pays a claim twice."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Protocol


def idempotency_key(claim_id: str, decision: str, amount: float) -> str:
    return hashlib.sha256(f"{claim_id}|{decision}|{amount:.2f}".encode()).hexdigest()[:32]


@dataclass(frozen=True)
class Entry:
    key: str
    claim_id: str
    decision: str
    amount: float


class Ledger(Protocol):
    def record(self, entry: Entry) -> bool:
        """Store the entry; False if its key was already recorded."""
        ...

    def entries(self, claim_id: str) -> list[Entry]: ...


class MemoryLedger:
    def __init__(self) -> None:
        self._rows: dict[str, Entry] = {}

    def record(self, entry: Entry) -> bool:
        if entry.key in self._rows:
            return False
        self._rows[entry.key] = entry
        return True

    def entries(self, claim_id: str) -> list[Entry]:
        return [e for e in self._rows.values() if e.claim_id == claim_id]


class PostgresLedger:
    DDL = """
    CREATE TABLE IF NOT EXISTS claim_decisions (
        idempotency_key text PRIMARY KEY,
        claim_id text NOT NULL,
        decision text NOT NULL,
        amount numeric(14, 2) NOT NULL,
        recorded_at timestamptz NOT NULL DEFAULT now()
    )"""

    def __init__(self, conn: Any) -> None:  # a psycopg Connection with autocommit
        self.conn = conn
        self.conn.execute(self.DDL)

    def record(self, entry: Entry) -> bool:
        cur = self.conn.execute(
            "INSERT INTO claim_decisions (idempotency_key, claim_id, decision, amount) "
            "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
            (entry.key, entry.claim_id, entry.decision, entry.amount),
        )
        return bool(cur.rowcount)

    def entries(self, claim_id: str) -> list[Entry]:
        rows = self.conn.execute(
            "SELECT idempotency_key, claim_id, decision, amount FROM claim_decisions "
            "WHERE claim_id = %s ORDER BY recorded_at",
            (claim_id,),
        ).fetchall()
        return [Entry(r[0], r[1], r[2], float(r[3])) for r in rows]
