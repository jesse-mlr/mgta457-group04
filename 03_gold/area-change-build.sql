-- =============================================================================
-- group_04 gold: area_change (one row per community area, for dashboard 3)
-- Sources (read-only): group_04.gold.{fact_trips, dim_area, dim_date}
-- Target (rebuilt each run): group_04.gold.area_change
--
-- Grain: one row per community area (77 rows). Rideshare only, pickup area.
-- All 77 areas are kept so the map has every outline; in_comparison marks the
-- 71 areas the zone comparison uses (new_zone and never_charged, edge areas
-- 22, 31, 35 left out).
-- Before = December 1 to 19 plus January 5 (20 days); after = January 8 to
-- February 28 (52 days). Day counts come from dim_date, not from the days an
-- area happens to have trips. last_winter_* columns use the same dates in 2024-25.
-- Units: change columns are percent (-4.76 means -4.76%);
-- change_vs_last_winter_points is change_pct minus last_winter_change_pct.
--
-- Acceptance criteria (independent recompute from the raw files, all 77 areas
-- checked in bi-project/notebooks/t9_area_change.py, passed Thursday, December 3, 2026):
--   77 rows, 71 in_comparison; before_trips total 4,802,023; after_trips total 12,051,120.
--   Summed by zone over in_comparison areas: new_zone -2.0014%, never_charged
--   -1.1402%, the same as did_2x2.
-- =============================================================================

CREATE OR REPLACE TABLE group_04.gold.area_change AS
WITH days AS (
  SELECT winter,
         COUNT(CASE WHEN period = 'before' AND NOT is_holiday_window THEN 1 END) AS before_days,
         COUNT(CASE WHEN period = 'after' THEN 1 END) AS after_days
  FROM group_04.gold.dim_date
  GROUP BY winter
),
sums AS (
  SELECT f.area, d.winter,
         SUM(CASE WHEN d.period = 'before' AND NOT d.is_holiday_window THEN f.trips END) AS before_trips,
         SUM(CASE WHEN d.period = 'after' THEN f.trips END) AS after_trips
  FROM group_04.gold.fact_trips f
  JOIN group_04.gold.dim_date d ON d.trip_date = f.trip_date
  WHERE f.service = 'rideshare'
  GROUP BY f.area, d.winter
),
avgs AS (
  SELECT s.area, s.winter, s.before_trips, s.after_trips,
         s.before_trips / y.before_days AS before_avg,
         s.after_trips / y.after_days AS after_avg
  FROM sums s JOIN days y ON y.winter = s.winter
)
SELECT a.area,
       a.area_name,
       a.zone_status,
       COALESCE(a.boundary_watch, false) AS boundary_watch,
       a.zone_status IN ('new_zone', 'never_charged') AND NOT COALESCE(a.boundary_watch, false) AS in_comparison,
       a.area IN (56, 76) AS is_airport_area,  -- Garfield Ridge (Midway) and O'Hare: holiday travel, not neighborhood riding
       a.median_household_income,
       a.income_group,
       a.total_population,
       c.before_trips,
       c.after_trips,
       c.before_avg AS before_avg_daily_trips,
       c.after_avg  AS after_avg_daily_trips,
       100 * (c.after_avg / c.before_avg - 1) AS change_pct,
       p.before_avg AS last_winter_before_avg_daily_trips,
       p.after_avg  AS last_winter_after_avg_daily_trips,
       100 * (p.after_avg / p.before_avg - 1) AS last_winter_change_pct,
       100 * (c.after_avg / c.before_avg - 1) - 100 * (p.after_avg / p.before_avg - 1) AS change_vs_last_winter_points
FROM group_04.gold.dim_area a
LEFT JOIN avgs c ON c.area = a.area AND c.winter = '2025-26'
LEFT JOIN avgs p ON p.area = a.area AND p.winter = '2024-25';
