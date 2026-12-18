# NfipClaims v3 code lists

Copied verbatim on 2026-12-13 from FEMA's OpenFemaDataSetFields API; the data dictionary page shows the same lists. No field refers to another document for its codes.

- Data dictionary: https://www.fema.gov/openfema-data-page/nfip-redacted-claims-v3
- Fields API: https://www.fema.gov/api/open/v1/OpenFemaDataSetFields?$filter=openFemaDataSet eq 'NfipClaims' and datasetVersion eq 3

"Rows" is our own count in NfipClaimsV3.parquet (2,731,064 claims, all years), not from FEMA.

## nonPaymentReasonBuilding

> Reason why a claim was not paid for a property structure. 
> TRRP Field: Claim Closed Without Payment Reason - Building

| Code | Meaning | Rows |
|---|---|---|
| 01 | Claim denied that was less than deductible | 127,549 |
| 02 | Seepage | 7,688 |
| 03 | Backup drains | 2,724 |
| 04 | Shrubs not covered | 1,025 |
| 05 | Sea wall | 2,710 |
| 06 | Not actual flood | 118,570 |
| 07 | Loss in progress | 1,194 |
| 08 | Failure to pursue claim | 22,092 |
| 09 | Debris removal only | 175 |
| 10 | Fire | 128 |
| 11 | Fence damage | 1,372 |
| 12 | Hydrostatic pressure | 432 |
| 13 | Drainage clogged | 101 |
| 14 | Boat piers | 1,814 |
| 15 | Not insured, damage before inception of policy | 1,154 |
| 16 | Not insured, wind damage | 14,155 |
| 17 | Type of erosion not included in definition of flood or flooding | 1,376 |
| 18 | Landslide | 1,001 |
| 19 | Type of mudflow not included in definition of flood or flooding | 384 |
| 20 | No demonstrable damage | 80,445 |
| 97 | Other | 130,956 |
| 98 | Error-delete claim (no assignment) | 37,580 |
| 99 | Erroneous assignment | 48,974 |

Blank: 2,127,465 rows. Codes in the data that FEMA does not document: none.

## nonPaymentReasonContents

> Reason why a claim was not paid for the contents of a property. 
> TRRP Field: Claim Closed Without Payment Reason - Contents

| Code | Meaning | Rows |
|---|---|---|
| 01 | Claim denied that was less than deductible | 92,241 |
| 02 | Seepage | 4,123 |
| 03 | Backup drains | 1,334 |
| 04 | Shrubs not covered | 372 |
| 05 | Sea wall | 1,073 |
| 06 | Not actual flood | 83,521 |
| 07 | Loss in progress | 1,370 |
| 08 | Failure to pursue claim | 17,848 |
| 09 | Debris removal only | 115 |
| 10 | Fire | 199 |
| 11 | Fence damage | 619 |
| 12 | Hydrostatic pressure | 192 |
| 13 | Drainage clogged | 49 |
| 14 | Boat piers | 437 |
| 15 | Not insured, damage before inception of policy | 763 |
| 16 | Not insured, wind damage | 9,412 |
| 17 | Type of erosion not included in definition of flood or flooding | 469 |
| 18 | Landslide | 687 |
| 19 | Type of mudflow not included in definition of flood or flooding | 263 |
| 20 | No demonstrable damage | 263,008 |
| 97 | Other | 292,710 |
| 98 | Error-delete claim (no assignment) | 39,798 |
| 99 | Erroneous assignment | 49,483 |

Blank: 1,870,978 rows. Codes in the data that FEMA does not document: none.

## causeOfDamage

> Indicates the method by which the insured's property and contents were damaged.

| Code | Meaning | Rows |
|---|---|---|
| 0 | Other causes | 207,449 |
| 1 | Tidal water overflow | 687,756 |
| 2 | Stream, river, or lake overflow | 548,290 |
| 3 | Alluvial fan overflow | 13,222 |
| 4 | Accumulation of rainfall or snowmelt | 1,211,122 |
| 7 | Erosion-demolition | 602 |
| 8 | Erosion-removal | 383 |
| 9 | Earth movement, landslide, land subsidence, sinkholes, etc. | 1,778 |
| A | Closed basin lake | 684 |
| B | Expedited claim handling process without site inspection | 15,810 |
| C | Expedited claim handling process follow-up site inspection | 430 |
| D | Expedited claim handling process by Adjusting Process Pilot Program (Remote Adjustment) | 5,531 |

Blank: 37,982 rows. Codes in the data that FEMA does not document: `5` (17), `6` (3), `@` (2), `N` (2), `Z` (1).

> NOTE: Due to certain provisions of the Upton Jones Amendment to the National Flood Insurance Act, cause of loss codes 7 and 8 may be used only if the date of loss is prior to September 23, 1995. More than one cause of loss code can be selected. For example, you may select 2 (stream, river, or lake overflow) and D (remote adjustment) on a single claim, or any combination of letters/numbers as appropriate

## buildingDeductibleCode

> The total deductible amount in dollars for buildings, both main and appurtenant, that can be applied against a loss.

| Code | Meaning | Rows |
|---|---|---|
| 0 | $500 | 943,928 |
| 1 | $1,000 | 548,585 |
| 2 | $2,000 | 249,052 |
| 3 | $3,000 | 20,558 |
| 4 | $4,000 | 5,988 |
| 5 | $5,000 | 181,898 |
| 9 | $750 | 130,990 |
| A | $10,000 | 30,948 |
| B | $15,000 | 268 |
| C | $20,000 | 393 |
| D | $25,000 | 5,236 |
| E | $50,000 | 3,298 |
| F | $1,250 | 271,920 |
| G | $1,500 | 20,516 |
| H | $200 - Used only in Group Flood Insurance Policies | 1,939 |

Blank: 315,547 rows. Codes in the data that FEMA does not document: none.

## contentsDeductibleCode

> The total deductible amount in dollars for contents in both main and apartment structures that can be applied against the loss.

| Code | Meaning | Rows |
|---|---|---|
| 0 | $500 | 1,169,153 |
| 1 | $1,000 | 451,381 |
| 2 | $2,000 | 146,462 |
| 3 | $3,000 | 8,832 |
| 4 | $4,000 | 2,352 |
| 5 | $5,000 | 64,773 |
| 9 | $750 | 85,791 |
| A | $10,000 | 13,098 |
| B | $15,000 | 124 |
| C | $20,000 | 143 |
| D | $25,000 | 1,211 |
| E | $50,000 | 1,182 |
| F | $1,250 | 205,542 |
| G | $1,500 | 11,221 |
| H | $200 - Used only in Group Flood Insurance Policies | 1,926 |

Blank: 567,873 rows. Codes in the data that FEMA does not document: none.
