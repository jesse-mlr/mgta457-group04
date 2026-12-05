-- =============================================================================
-- group_04 gold: fee_daily (proof of where and when the $1.50 fee landed)
-- Sources (read-only): group_04.bronze.fee_check, group_04.gold.dim_area
-- Target (rebuilt each run): group_04.gold.fee_daily
--
-- Grain: one row per day per zone group, December 25, 2025 to January 21, 2026
--   (28 days; fee_check was only pulled for these dates).
--   Zone groups: new_zone, old_downtown, never_charged, with boundary_watch
--   marking the edge areas 22, 31, 35 (filter boundary_watch = false to match
--   the comparison tables).
--
-- Method: every rideshare trip carries a city charge of $1.23 outside the zone
--   and $2.73 inside it ($1.50 fee on top). Other amounts in fee_check are mixed
--   charges (airport and other taxes) and say nothing about the zone, so the
--   share is measured among trips at exactly $1.23 or $2.73.
--
-- Units: share_at_2_73_pct is percent (98.70 means 98.7%).
--
-- Acceptance criteria (independent recompute from the raw file):
--   rows 112 (28 days x 4 groups); bronze total 679,344 trips.
--   group (boundary_watch false unless noted)  trips    at $1.23  at $2.73
--   new_zone                                   165,336  25,030    34,076
--   old_downtown                               280,929  16,772    62,587
--   never_charged                              205,941  52,922       268
--   never_charged, boundary_watch true          27,138   7,445       487
--   share at $2.73, new_zone: Dec 29 3.45, Jan 7 0.10, Jan 8 76.24, Jan 21 98.70
--   share at $2.73, never_charged: Jan 8 0.36, Jan 21 0.83
-- =============================================================================

CREATE OR REPLACE TABLE group_04.gold.fee_daily AS
WITH f AS (
  SELECT TO_DATE(SUBSTR(trip_date, 1, 10))          AS trip_date,
         CAST(pickup_community_area AS INT)         AS area,
         CAST(additional_charges AS DECIMAL(10,2))  AS charge,
         CAST(trips AS BIGINT)                      AS trips
  FROM group_04.bronze.fee_check
  WHERE pickup_community_area IS NOT NULL AND pickup_community_area <> ''
)
SELECT f.trip_date,
       a.zone_status,
       COALESCE(a.boundary_watch, false)                         AS boundary_watch,
       f.trip_date >= DATE'2026-01-08'                           AS fee_charged,
       SUM(f.trips)                                              AS trips,
       SUM(CASE WHEN f.charge = 1.23 THEN f.trips ELSE 0 END)    AS trips_at_1_23,
       SUM(CASE WHEN f.charge = 2.73 THEN f.trips ELSE 0 END)    AS trips_at_2_73,
       100 * SUM(CASE WHEN f.charge = 2.73 THEN f.trips ELSE 0 END)
           / NULLIF(SUM(CASE WHEN f.charge IN (1.23, 2.73) THEN f.trips ELSE 0 END), 0) AS share_at_2_73_pct
FROM f
JOIN group_04.gold.dim_area a ON a.area = f.area
GROUP BY f.trip_date, a.zone_status, COALESCE(a.boundary_watch, false);
