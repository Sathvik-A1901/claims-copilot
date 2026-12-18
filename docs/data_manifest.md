# Claims Copilot data manifest

All files were fetched from www.fema.gov (OpenFEMA) on 2026-12-10. Times are UTC.

## Data files

| File | Size (bytes) | SHA-256 | Source URL | Downloaded | lastDataSetRefresh |
|---|---|---|---|---|---|
| raw/NfipClaimsV3.parquet | 107,977,813 | 96a3e607e9d649811c7a863715af76a72bdb456c0372a9fa138be0d6cba6f43e | https://www.fema.gov/about/reports-and-data/openfema/v3/NfipClaimsV3.parquet | 2026-12-10T19:09:46Z | 2026-11-16T19:24:11.425Z |
| NfipMultipleLossProperties (v1) | not downloaded | n/a | https://www.fema.gov/api/open/v1/NfipMultipleLossProperties.{parquet,csv} | failed with HTTP 404 at 2026-12-10T19:09Z | 2026-10-22T20:19:22.171Z (from catalog) |

## Catalog responses (OpenFEMA DataSets API)

| File | Size (bytes) | SHA-256 | Source URL |
|---|---|---|---|
| raw/DataSets_FimaNfipClaims.json | 299 | 65e19a4bb37c59cd61f94505301d252c6a212ba594cd8e87fa07719d428e2145 | https://www.fema.gov/api/open/v1/DataSets?$filter=name eq 'FimaNfipClaims' (returns no datasets) |
| raw/DataSets_NfipClaims.json | 5,583 | 79f2f435375e1a1b90ec60ce4c18b00230dcb85f30afad40aeead0d624680503 | https://www.fema.gov/api/open/v1/DataSets?$filter=name eq 'NfipClaims' |
| raw/DataSets_NfipMultipleLossProperties.json | 4,860 | 80baad47e6846bbdb1da5106c418d316bfb2a771baa8cfc96d2d1e3874fa26d1 | https://www.fema.gov/api/open/v1/DataSets?$filter=name eq 'NfipMultipleLossProperties' |

## Notes

- **FimaNfipClaims v2 is no longer published.** The catalog has no dataset by that name, and https://www.fema.gov/api/open/v2/FimaNfipClaims returns 404. The current catalog lists the successor, `NfipClaims` **version 3**: 2,731,064 records, data dictionary https://www.fema.gov/openfema-data-page/nfip-redacted-claims-v3. I downloaded the v3 file instead.
- **NfipMultipleLossProperties v1:** the catalog lists it with 240,932 records and csv/json/jsona/parquet distributions. The .parquet URL, the .csv URL and the plain API endpoint (`/api/open/v1/NfipMultipleLossProperties?$top=1`) all returned HTTP 404 with FEMA's "experiencing..." error page. The v3 NfipClaims API answered 200 at the same moment, so the problem is limited to this dataset.

## NfipClaims v3 stats (pyarrow 16.1.0, anaconda3)

- Rows: 2,731,064
- Columns: 84
- dateOfLoss: type date32, 0 nulls, min 1978-01-01, max 2026-11-14
- Rows with dateOfLoss >= 2001-01-01: 1,667,507
