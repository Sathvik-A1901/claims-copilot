"""Load the claims Parquet file into Postgres (raw.nfip_claims) and build core views.

    python -m ingest.load_postgres

Streams record batches through COPY, so memory stays flat for 2.7M rows.
"""

from __future__ import annotations

import io
from pathlib import Path

import psycopg
import pyarrow as pa
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

from ingest.config import Settings

SQL_DIR = Path(__file__).parent / "sql"

PG_TYPES = {
    pa.types.is_boolean: "boolean",
    pa.types.is_integer: "bigint",
    pa.types.is_floating: "double precision",
    pa.types.is_decimal: "numeric",
    pa.types.is_date: "date",
    pa.types.is_timestamp: "timestamptz",
}


def pg_type(t: pa.DataType) -> str:
    for check, name in PG_TYPES.items():
        if check(t):
            return name
    return "text"


def create_table_sql(schema: pa.Schema) -> str:
    cols = ",\n  ".join(f'"{f.name}" {pg_type(f.type)}' for f in schema)
    return f"CREATE TABLE raw.nfip_claims (\n  {cols}\n)"


def load(parquet: Path, dsn: str, batch_size: int = 100_000) -> int:
    pf = pq.ParquetFile(parquet)
    total = 0
    with psycopg.connect(dsn) as conn:
        conn.execute("CREATE SCHEMA IF NOT EXISTS raw")
        conn.execute("DROP TABLE IF EXISTS raw.nfip_claims CASCADE")
        conn.execute(create_table_sql(pf.schema_arrow))
        cols = ", ".join(f'"{n}"' for n in pf.schema_arrow.names)
        with conn.cursor() as cur:
            for batch in pf.iter_batches(batch_size=batch_size):
                buf = io.BytesIO()
                pacsv.write_csv(
                    pa.Table.from_batches([batch]),
                    buf,
                    write_options=pacsv.WriteOptions(include_header=False),
                )
                with cur.copy(f"COPY raw.nfip_claims ({cols}) FROM STDIN (FORMAT csv)") as cp:
                    cp.write(buf.getvalue())
                total += batch.num_rows
                print(f"loaded {total:,} rows", flush=True)
        for sql_file in sorted(SQL_DIR.glob("*.sql")):
            conn.execute(sql_file.read_text())
    return total


def main() -> None:
    s = Settings()
    n = load(s.claims_parquet, s.database_url)
    print(f"done: {n:,} rows in raw.nfip_claims")


if __name__ == "__main__":
    main()
