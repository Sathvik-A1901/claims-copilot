-- Typed, derived view over raw.nfip_claims. Derivation rules live in ingest/derive.py
-- and are mirrored here; tests/test_derive.py keeps the two in step.
CREATE SCHEMA IF NOT EXISTS core;

DROP VIEW IF EXISTS core.claims;
CREATE VIEW core.claims AS
SELECT
  "id"                                   AS claim_id,
  "dateOfLoss"::date                     AS date_of_loss,
  "occupancyType"                        AS occupancy_type,
  "condominiumCoverageTypeCode"          AS condo_code,
  CASE
    WHEN upper(coalesce("condominiumCoverageTypeCode", '')) IN ('A', 'H', 'L') THEN 'RCBAP'
    WHEN "occupancyType" IN (4, 6, 17, 18, 19) THEN 'GENERAL_PROPERTY'
    WHEN "occupancyType" IN (3, 13, 15) THEN 'GENERAL_PROPERTY'
    WHEN "occupancyType" IS NULL THEN NULL
    ELSE 'DWELLING'
  END                                    AS policy_form,
  coalesce("amountPaidOnBuildingClaim", 0)
    + coalesce("amountPaidOnContentsClaim", 0)
    + coalesce("amountPaidOnIncreasedCostOfComplianceClaim", 0) AS total_paid,
  CASE
    WHEN coalesce("amountPaidOnBuildingClaim", 0)
       + coalesce("amountPaidOnContentsClaim", 0)
       + coalesce("amountPaidOnIncreasedCostOfComplianceClaim", 0) > 0 THEN 'PAID'
    ELSE 'CLOSED_WITHOUT_PAYMENT'
  END                                    AS outcome,
  "buildingDamageAmount"                 AS building_damage,
  "contentsDamageAmount"                 AS contents_damage,
  "netBuildingPaymentAmount"             AS net_building_payment,
  "netContentsPaymentAmount"             AS net_contents_payment,
  "totalBuildingInsuranceCoverage"       AS building_coverage,
  "totalContentsInsuranceCoverage"       AS contents_coverage,
  "buildingDeductibleCode"               AS building_deductible_code,
  "contentsDeductibleCode"               AS contents_deductible_code,
  "nonPaymentReasonBuilding"             AS non_payment_reason_building,
  "nonPaymentReasonContents"             AS non_payment_reason_contents,
  "causeOfDamage"                        AS cause_of_damage
FROM raw.nfip_claims;
