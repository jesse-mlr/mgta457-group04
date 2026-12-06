-- =============================================================================
-- group_04 gold: star schema (dim_date, dim_area, fact_trips)
-- Sources (read-only): group_04.silver.{rides, area_zone, area_context, weather_daily}
-- Targets (rebuilt each run): group_04.gold.{dim_date, dim_area, fact_trips}
-- Owner: Marvi Basile
--
-- Grain:
--   dim_date    one row per date, December 1 to February 28, both winters (180 rows)
--   dim_area    one row per community area (77 rows)
--   fact_trips  one row per pickup area x date x hour x service
-- Measures in fact_trips are additive totals, so any average is computed as
-- total / trips (e.g. SUM(total_fare) / SUM(trips)), never an average of averages.
-- Every statement uses CREATE OR REPLACE, so a rerun gives the same result.
--
-- Period labels in dim_date (team rules):
--   before      December 1 to January 5 (the holiday window December 20 to
--               January 4 is flagged in is_holiday_window and left out by the
--               comparisons, leaving 20 days)
--   transition  January 6 and 7 (law in force, charge visible in the data from January 8)
--   after       January 8 to February 28 (52 days)
--
-- Acceptance criteria (checks at the end of this script):
--   fact_trips: one row per key; trips equal silver.rides for every service and winter:
--     rideshare 2024-25 22,708,802   rideshare 2025-26 22,463,246
--     taxi      2024-25  1,378,832   taxi      2025-26  1,465,742   total 48,016,622
--   dim_area: 77 rows, 6 new_zone, 3 old_downtown, 68 never_charged
--   dim_date: 180 rows; per winter 36 before, 2 transition, 52 after; no null weather
-- =============================================================================

-- dim_date ---------------------------------------------------------------------
CREATE OR REPLACE TABLE group_04.gold.dim_date AS
WITH dates AS (
  SELECT explode(sequence(DATE'2024-12-01', DATE'2025-02-28', INTERVAL 1 DAY)) AS trip_date
  UNION ALL
  SELECT explode(sequence(DATE'2025-12-01', DATE'2026-02-28', INTERVAL 1 DAY)) AS trip_date
),
labeled AS (
  SELECT
    trip_date,
    -- the winter is named after the year its December falls in
    CASE WHEN month(trip_date) = 12 THEN year(trip_date) ELSE year(trip_date) - 1 END AS winter_start
  FROM dates
)
SELECT
  l.trip_date,
  date_format(l.trip_date, 'EEE')                      AS day_of_week,
  dayofweek(l.trip_date) IN (1, 7)                     AS is_weekend,   -- 1 = Sunday, 7 = Saturday
  concat(CAST(l.winter_start AS STRING), '-',
         right(CAST(l.winter_start + 1 AS STRING), 2)) AS winter,       -- e.g. 2025-26
  CASE
    WHEN month(l.trip_date) = 12
      OR (month(l.trip_date) = 1 AND day(l.trip_date) < 6)   THEN 'before'
    WHEN month(l.trip_date) = 1 AND day(l.trip_date) IN (6, 7) THEN 'transition'
    ELSE 'after'
  END                                                  AS period,
  (month(l.trip_date) = 12 AND day(l.trip_date) >= 20)
    OR (month(l.trip_date) = 1 AND day(l.trip_date) <= 4) AS is_holiday_window,  -- December 20 to January 4
  w.temp_max_f,
  w.snow_in
FROM labeled l
LEFT JOIN group_04.silver.weather_daily w
  ON w.weather_date = l.trip_date;

-- dim_area ---------------------------------------------------------------------
-- income_group = income quartile, 1 = lowest, 4 = highest
CREATE OR REPLACE TABLE group_04.gold.dim_area AS
SELECT
  z.area,
  z.area_name,
  z.zone_status,
  z.boundary_watch,
  c.median_household_income,
  c.total_population,
  NTILE(4) OVER (ORDER BY c.median_household_income) AS income_group
FROM group_04.silver.area_zone z
LEFT JOIN group_04.silver.area_context c
  ON c.area = z.area;

-- fact_trips -------------------------------------------------------------------
-- silver.rides also splits by dropoff area and shared/solo; those rows are summed
-- up to the gold grain here
CREATE OR REPLACE TABLE group_04.gold.fact_trips AS
SELECT
  pickup_area                                 AS area,
  trip_date,
  trip_hour,
  service,                                                     -- rideshare / taxi
  SUM(trips)                                  AS trips,
  SUM(short_trips)                            AS short_trips,
  SUM(CASE WHEN shared THEN trips ELSE 0 END) AS shared_trips,
  SUM(total_fare)                             AS total_fare,
  SUM(total_paid)                             AS total_paid,
  SUM(total_extra)                            AS total_extra,
  SUM(total_miles)                            AS total_miles,
  SUM(total_seconds)                          AS total_seconds,
  SUM(total_tip)                              AS total_tip,
  SUM(total_tolls)                            AS total_tolls
FROM group_04.silver.rides
GROUP BY pickup_area, trip_date, trip_hour, service;

-- Checks (write, audit, publish) ---------------------------------------------------

-- 1. fact_trips: one row per key (expect 0 rows)
SELECT area, trip_date, trip_hour, service, COUNT(*) AS n
FROM group_04.gold.fact_trips
GROUP BY area, trip_date, trip_hour, service
HAVING n > 1;

-- 2. fact_trips: totals match silver for each service and winter (the two columns must be equal)
SELECT s.service, s.winter, s.trips AS silver_trips, g.trips AS gold_trips
FROM (SELECT service, winter, SUM(trips) AS trips
      FROM group_04.silver.rides GROUP BY service, winter) s
JOIN (SELECT f.service, d.winter, SUM(f.trips) AS trips
      FROM group_04.gold.fact_trips f
      JOIN group_04.gold.dim_date d ON d.trip_date = f.trip_date
      GROUP BY f.service, d.winter) g
  ON g.service = s.service AND g.winter = s.winter
ORDER BY s.winter, s.service;

-- 3. dim_area: expect 6 new_zone, 3 old_downtown, 68 never_charged (77 total)
SELECT zone_status, COUNT(*) AS areas
FROM group_04.gold.dim_area
GROUP BY zone_status;

-- 4. dim_date: per winter expect 36 before, 2 transition, 52 after, and 0 null weather
SELECT winter, period, COUNT(*) AS days,
       SUM(CASE WHEN temp_max_f IS NULL OR snow_in IS NULL THEN 1 ELSE 0 END) AS null_weather
FROM group_04.gold.dim_date
GROUP BY winter, period
ORDER BY winter, period;
