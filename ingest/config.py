"""Settings shared by the ingest scripts."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# NfipClaims v3 replaced FimaNfipClaims v2, which now returns 404 (checked 2026-12-10).
CLAIMS_DATASET = "NfipClaims"
CLAIMS_PARQUET_URL = "https://www.fema.gov/about/reports-and-data/openfema/v3/NfipClaimsV3.parquet"
MULTI_LOSS_DATASET = "NfipMultipleLossProperties"
DATASETS_API = "https://www.fema.gov/api/open/v1/DataSets"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://claims:claims@localhost:5432/claims"
    claims_parquet: Path = Path("data/raw/NfipClaimsV3.parquet")
    data_dir: Path = Path("data/raw")
