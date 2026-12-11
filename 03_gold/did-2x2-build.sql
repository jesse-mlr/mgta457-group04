-- =============================================================================
-- group_04 gold: did_2x2 (headline difference-in-differences, dashboard 1)
-- Sources (read-only): group_04.gold.{fact_trips, dim_area, dim_date}
-- Target (rebuilt each run): group_04.gold.did_2x2
-- Verified against the existing table row by row on 2026-12-10 (4 of 4 rows match).
--
-- Grain: one row per zone x period (2 zones x 2 periods = 4 rows), winter 2025-26.
-- Team rules: rideshare only; new_zone vs never_charged; edge areas 22, 31, 35
--   (boundary_watch) left out; before = December 1 to 19 plus January 5
--   (20 days, holiday window left out); after = January 8 to February 28 (52 days).
--
-- Columns:
--   days, trips       days in the period and total trips
--   avg_daily_trips   trips / days (SUM over days, never an average of averages)
--   change_pct        (after avg / before avg - 1) x 100, the same on both rows of a zone
--   did_pct_points    new_zone change_pct minus never_charged change_pct, on every row
--
-- Acceptance criteria:
--   zone           period  days  trips      avg_daily_trips  change_pct
--   never_charged  before    20  1,965,802      98,290.10     -1.1402
--   never_charged  after     52  5,052,811      97,169.44     -1.1402
--   new_zone       before    20  1,083,879      54,193.95     -2.0014
--   new_zone       after     52  2,761,684      53,109.31     -2.0014
--   did_pct_points = -0.8613 on every row; equals did_checks "Team rules" 2025-26.
-- =============================================================================

CREATE OR REPLACE TABLE group_04.gold.did_2x2 AS
WITH daily AS (
  SELECT d.trip_date, d.period, a.zone_status, SUM(f.trips) AS trips
  FROM group_04.gold.fact_trips f
  JOIN group_04.gold.dim_area a ON a.area = f.area
  JOIN group_04.gold.dim_date d ON d.trip_date = f.trip_date
  WHERE f.service = 'rideshare'
    AND d.winter = '2025-26'
    AND a.zone_status IN ('new_zone', 'never_charged')
    AND NOT COALESCE(a.boundary_watch, false)
    AND d.period IN ('before', 'after')
    AND NOT d.is_holiday_window
  GROUP BY d.trip_date, d.period, a.zone_status
),
cells AS (
  SELECT zone_status, period,
         COUNT(*)                AS days,
         SUM(trips)              AS trips,
         SUM(trips) / COUNT(*)   AS avg_daily_trips
  FROM daily
  GROUP BY zone_status, period
),
zone_change AS (
  SELECT zone_status,
         (MAX(CASE WHEN period = 'after'  THEN avg_daily_trips END)
          / MAX(CASE WHEN period = 'before' THEN avg_daily_trips END) - 1) * 100 AS change_pct
  FROM cells
  GROUP BY zone_status
)
SELECT
  c.zone_status,
  c.period,
  c.days,
  c.trips,
  c.avg_daily_trips,
  z.change_pct,
  MAX(CASE WHEN z.zone_status = 'new_zone'      THEN z.change_pct END) OVER ()
  - MAX(CASE WHEN z.zone_status = 'never_charged' THEN z.change_pct END) OVER () AS did_pct_points
FROM cells c
JOIN zone_change z ON z.zone_status = c.zone_status;

-- Checks -----------------------------------------------------------------------

-- 1. Compare with the acceptance criteria above (4 rows)
SELECT * FROM group_04.gold.did_2x2 ORDER BY zone_status, period;

-- 2. Same headline as did_checks (the two columns must be equal: -0.8613)
SELECT
  (SELECT ROUND(MAX(did_pct_points), 4) FROM group_04.gold.did_2x2) AS did_2x2,
  (SELECT ROUND(did_pct_points, 4) FROM group_04.gold.did_checks
    WHERE rule_set = 'Team rules' AND winter = '2025-26')            AS did_checks;
