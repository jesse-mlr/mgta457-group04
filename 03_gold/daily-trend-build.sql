-- =============================================================================
-- group_04 gold: daily_trend (daily rides indexed to the before average, dashboard 1)
-- Sources (read-only): group_04.gold.{fact_trips, dim_area, dim_date}
-- Target (rebuilt each run): group_04.gold.daily_trend
-- Verified against the existing table row by row on 2026-12-10 (1,080 of 1,080 rows match).
--
-- Grain: one row per date x zone x service
--   (180 dates x 3 zones x 2 services = 1,080 rows), both winters, every day kept
--   (holidays and transition days included, so the chart can shade them).
-- Rules: edge areas 22, 31, 35 (boundary_watch) left out of never_charged;
--   old_downtown kept as its own zone for context.
--
-- index_vs_before = trips that day / average daily trips in the same winter's
--   "before" period (December 1 to 19 plus January 5, holiday window left out) x 100.
--   100 = a normal day before the fee, for that zone, service and winter.
--
-- Acceptance criteria (checks at the end):
--   1,080 rows, one per date x zone x service
--   index_vs_before averages exactly 100 over the 20 before days of every
--   zone, service and winter (12 groups)
--   rideshare trips on the team-rule days match did_2x2 (2025-26)
-- =============================================================================

CREATE OR REPLACE TABLE group_04.gold.daily_trend AS
WITH daily AS (
  SELECT f.trip_date, d.winter, d.period, d.is_holiday_window,
         a.zone_status, f.service, SUM(f.trips) AS trips
  FROM group_04.gold.fact_trips f
  JOIN group_04.gold.dim_area a ON a.area = f.area
  JOIN group_04.gold.dim_date d ON d.trip_date = f.trip_date
  WHERE NOT COALESCE(a.boundary_watch, false)
  GROUP BY f.trip_date, d.winter, d.period, d.is_holiday_window, a.zone_status, f.service
),
before_avg AS (
  SELECT winter, zone_status, service, AVG(trips) AS avg_before
  FROM daily
  WHERE period = 'before' AND NOT is_holiday_window
  GROUP BY winter, zone_status, service
)
SELECT
  x.trip_date,
  x.zone_status,
  x.service,
  x.trips,
  100 * x.trips / b.avg_before AS index_vs_before
FROM daily x
JOIN before_avg b
  ON b.winter = x.winter AND b.zone_status = x.zone_status AND b.service = x.service;

-- Checks -----------------------------------------------------------------------

-- 1. Grain: expect 1080 rows and 1080 distinct keys
SELECT COUNT(*) AS n_rows,
       COUNT(DISTINCT trip_date, zone_status, service) AS n_keys
FROM group_04.gold.daily_trend;

-- 2. The before days average exactly 100 (expect 12 rows, all 100.0)
SELECT d.winter, t.zone_status, t.service, ROUND(AVG(t.index_vs_before), 6) AS avg_index
FROM group_04.gold.daily_trend t
JOIN group_04.gold.dim_date d ON d.trip_date = t.trip_date
WHERE d.period = 'before' AND NOT d.is_holiday_window
GROUP BY d.winter, t.zone_status, t.service
ORDER BY d.winter, t.zone_status, t.service;

-- 3. Consistent with did_2x2: rideshare trips on the team-rule days (expect equal columns)
SELECT t.zone_status, d.period, SUM(t.trips) AS daily_trend_trips, MAX(x.trips) AS did_2x2_trips
FROM group_04.gold.daily_trend t
JOIN group_04.gold.dim_date d ON d.trip_date = t.trip_date
JOIN group_04.gold.did_2x2 x ON x.zone_status = t.zone_status AND x.period = d.period
WHERE t.service = 'rideshare' AND d.winter = '2025-26'
  AND d.period IN ('before', 'after') AND NOT d.is_holiday_window
GROUP BY t.zone_status, d.period
ORDER BY t.zone_status, d.period;
