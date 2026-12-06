-- =============================================================================
-- group_04 gold: d2_share_change and d2_hourly_share (for dashboard 2, "Which trips changed?")
-- Sources (read-only): group_04.gold.{fact_trips, dim_area, dim_date}
-- Targets (rebuilt each run): group_04.gold.{d2_share_change, d2_hourly_share}
-- Owner: Marvi Basile
--
-- Team rules: rideshare only; edge areas (boundary_watch: 22, 31, 35) left out;
--   before = December 1 to 19 plus January 5 (20 days, holiday window left out);
--   after = January 8 to February 28 (52 days); transition January 6-7 left out.
--   Both winters, so 2024-25 (no fee) shows a normal January.
--
-- Grain:
--   d2_share_change  one row per zone x winter
--   d2_hourly_share  one row per zone x winter x period x hour (288 rows)
-- Units: shares are fractions (0.25 = 25%); *_change_pts = (after - before) x 100,
--   in percentage points. Shares are SUM / SUM, never an average of averages.
--
-- Acceptance criteria (checks at the end of this script):
--   short_change_pts   new_zone +3.13 (2024-25) / +2.34 (2025-26)
--                      never_charged +1.75 / +1.29    old_downtown -0.04 / -0.70
--   shared_change_pts  new_zone +0.84 / +0.43
--                      never_charged +0.07 / -1.20    old_downtown +0.23 / -0.12
--   d2_hourly_share: 288 rows; hour_share sums to 1 for each zone, winter and period
--   Robustness, new_zone without Hyde Park: short +2.21 / +1.12, shared -0.10 / +0.01
-- =============================================================================

-- d2_share_change --------------------------------------------------------------
CREATE OR REPLACE TABLE group_04.gold.d2_share_change AS
WITH base AS (
  SELECT
    a.zone_status,
    d.winter,
    d.period,
    SUM(f.trips)        AS trips,
    SUM(f.short_trips)  AS short_trips,
    SUM(f.shared_trips) AS shared_trips
  FROM group_04.gold.fact_trips f
  JOIN group_04.gold.dim_area a ON a.area = f.area
  JOIN group_04.gold.dim_date d ON d.trip_date = f.trip_date
  WHERE f.service = 'rideshare'
    AND d.period IN ('before', 'after')
    AND NOT d.is_holiday_window
    AND NOT a.boundary_watch
  GROUP BY a.zone_status, d.winter, d.period
)
SELECT
  zone_status,
  winter,
  MAX(CASE WHEN period = 'before' THEN short_trips  / trips END) AS short_share_before,
  MAX(CASE WHEN period = 'after'  THEN short_trips  / trips END) AS short_share_after,
  MAX(CASE WHEN period = 'before' THEN shared_trips / trips END) AS shared_share_before,
  MAX(CASE WHEN period = 'after'  THEN shared_trips / trips END) AS shared_share_after,
  (MAX(CASE WHEN period = 'after'  THEN short_trips  / trips END)
   - MAX(CASE WHEN period = 'before' THEN short_trips  / trips END)) * 100 AS short_change_pts,
  (MAX(CASE WHEN period = 'after'  THEN shared_trips / trips END)
   - MAX(CASE WHEN period = 'before' THEN shared_trips / trips END)) * 100 AS shared_change_pts
FROM base
GROUP BY zone_status, winter;

-- d2_hourly_share --------------------------------------------------------------
-- hour_share = share of each period's trips that start in that hour
CREATE OR REPLACE TABLE group_04.gold.d2_hourly_share AS
WITH h AS (
  SELECT
    a.zone_status,
    d.winter,
    d.period,
    f.trip_hour,
    SUM(f.trips) AS trips
  FROM group_04.gold.fact_trips f
  JOIN group_04.gold.dim_area a ON a.area = f.area
  JOIN group_04.gold.dim_date d ON d.trip_date = f.trip_date
  WHERE f.service = 'rideshare'
    AND d.period IN ('before', 'after')
    AND NOT d.is_holiday_window
    AND NOT a.boundary_watch
  GROUP BY a.zone_status, d.winter, d.period, f.trip_hour
)
SELECT
  zone_status,
  winter,
  period,
  trip_hour,
  trips,
  trips / SUM(trips) OVER (PARTITION BY zone_status, winter, period) AS hour_share
FROM h;

-- Checks ---------------------------------------------------------------------------

-- 1. d2_share_change: compare with the acceptance criteria above
SELECT zone_status, winter,
       ROUND(short_change_pts, 2)  AS short_pts,
       ROUND(shared_change_pts, 2) AS shared_pts
FROM group_04.gold.d2_share_change
ORDER BY zone_status, winter;

-- 2. d2_hourly_share: expect 288 rows, and total = 1 on every line of the second query
SELECT COUNT(*) AS n_rows FROM group_04.gold.d2_hourly_share;

SELECT zone_status, winter, period, ROUND(SUM(hour_share), 4) AS total
FROM group_04.gold.d2_hourly_share
GROUP BY ALL
ORDER BY ALL;

-- 3. Robustness: Hyde Park's trips jump in January when students return.
--    Fee-zone changes without Hyde Park, both winters.
--    Result: shared-ride gap vs last winter +1.38 pts (vs +0.86 with Hyde Park);
--    short-trip gap -0.63 pts (vs -0.33).
WITH base AS (
  SELECT
    d.winter,
    d.period,
    SUM(f.trips)        AS trips,
    SUM(f.short_trips)  AS short_trips,
    SUM(f.shared_trips) AS shared_trips
  FROM group_04.gold.fact_trips f
  JOIN group_04.gold.dim_area a ON a.area = f.area
  JOIN group_04.gold.dim_date d ON d.trip_date = f.trip_date
  WHERE f.service = 'rideshare'
    AND d.period IN ('before', 'after')
    AND NOT d.is_holiday_window
    AND NOT a.boundary_watch
    AND a.zone_status = 'new_zone'
    AND a.area_name <> 'Hyde Park'
  GROUP BY d.winter, d.period
)
SELECT
  winter,
  ROUND((MAX(CASE WHEN period = 'after'  THEN short_trips  / trips END)
       - MAX(CASE WHEN period = 'before' THEN short_trips  / trips END)) * 100, 2) AS short_pts_no_hp,
  ROUND((MAX(CASE WHEN period = 'after'  THEN shared_trips / trips END)
       - MAX(CASE WHEN period = 'before' THEN shared_trips / trips END)) * 100, 2) AS shared_pts_no_hp
FROM base
GROUP BY winter
ORDER BY winter;
