-- =============================================================================
-- group_04 silver layer build
-- Sources (read-only, never modified): group_04.bronze.{acs_tracts, tract_xwalk,
--   weather_ohare, community_areas}
-- Targets (rebuilt atomically each run): group_04.silver.{area_context, weather_daily}
--
-- Reviewer acceptance criteria (verified 2026-12-01):
--   area_context:  77 rows; SUM(total_population) = 2,670,992;
--                  SUM(tract_count) = 785; SUM(tracts_with_income) = 766;
--                  no negative incomes.
--   weather_daily: 516 rows, 516 distinct weather dates (2024-11-01 .. 2026-03-31),
--                  no nulls, temp_min_f never above temp_max_f.
--
-- Rules honored throughout:
--   * Column names/types exactly per spec; `area` INT (never area_number) is the
--     join key in every table. weather_date, never `date` (reserved word).
--   * Tract codes stay text; 11-digit key built as '17' || '031' || tract.
--   * B19013_001E = -666666666 means missing income: null it, keep the tract's
--     population, and leave it out of the (population-weighted) income average.
--   * tract_xwalk is one row per tract per day for 7 days with no date column:
--     sum trips per (tract, area), then keep the area with the most trips per
--     tract. Skip rows with a blank area.
--   * Trip times are Chicago local time even though they look like UTC; never
--     convert time zones. (No time columns in these two tables.)
--   * Never average an avg_ column; downstream averages are SUM(total_x)/SUM(trips).
-- =============================================================================


-- =============================================================================
-- 1) silver.weather_daily — one row per day at O'Hare (USW00094846)
--    Bronze is one row per day already; cast strings to proper types.
--    Units: TMAX/TMIN degrees Fahrenheit; PRCP/SNOW/SNWD inches.
-- =============================================================================
CREATE OR REPLACE TABLE group_04.silver.weather_daily AS
SELECT
  CAST(w.weather_date_str AS DATE)             AS weather_date,
  w.station,
  CAST(NULLIF(w.tmax, '-666666666') AS DOUBLE)  AS temp_max_f,
  CAST(NULLIF(w.tmin, '-666666666') AS DOUBLE)  AS temp_min_f,
  CAST(NULLIF(w.prcp, '-666666666') AS DOUBLE)  AS precip_in,
  CAST(NULLIF(w.snow, '-666666666') AS DOUBLE)  AS snow_in,
  CAST(NULLIF(w.snwd, '-666666666') AS DOUBLE)  AS snow_depth_in
FROM (
  SELECT DATE AS weather_date_str, STATION AS station, TMAX AS tmax, TMIN AS tmin,
         PRCP AS prcp, SNOW AS snow, SNWD AS snwd
  FROM group_04.bronze.weather_ohare
  WHERE DATE IS NOT NULL
) w;


-- =============================================================================
-- 2) silver.area_context — one row per community area (77 rows)
--    median_household_income = population-weighted mean of tract median incomes,
--    using only tracts with a valid income (sentinel tracts keep their
--    population but are excluded from the income weights).
-- =============================================================================
CREATE OR REPLACE TABLE group_04.silver.area_context AS
WITH xwalk_pairs AS (
  -- tract_xwalk is one row per tract per day (no date column):
  -- sum trips per (tract, area) first, or every tract is counted 7 times
  SELECT
    pickup_census_tract,
    CAST(pickup_community_area AS INT) AS area,
    SUM(CAST(trips AS BIGINT)) AS total_trips
  FROM group_04.bronze.tract_xwalk
  WHERE pickup_community_area IS NOT NULL AND pickup_community_area != ''
    AND pickup_census_tract IS NOT NULL AND pickup_census_tract != ''
  GROUP BY pickup_census_tract, CAST(pickup_community_area AS INT)
),
xwalk AS (
  -- Reduce to one row per tract: keep the community area with the most summed trips
  SELECT pickup_census_tract, area
  FROM (
    SELECT
      pickup_census_tract,
      area,
      ROW_NUMBER() OVER (PARTITION BY pickup_census_tract ORDER BY total_trips DESC, area) AS rn
    FROM xwalk_pairs
  )
  WHERE rn = 1
),
tract_stats AS (
  -- 11-digit GEOID built as text; tract codes are never cast to numbers
  SELECT
    '17' || '031' || a.tract AS geoid,
    CAST(a.acs_year AS INT) AS acs_year,
    CASE WHEN a.B19013_001E = '-666666666' THEN NULL
         ELSE CAST(a.B19013_001E AS DOUBLE) END AS median_income,
    CAST(a.B01003_001E AS BIGINT) AS population
  FROM group_04.bronze.acs_tracts a
),
area_stats AS (
  SELECT
    x.area,
    MAX(t.acs_year) AS acs_year,
    COUNT(*) AS tract_count,
    SUM(CASE WHEN t.median_income IS NOT NULL THEN 1 ELSE 0 END) AS tracts_with_income,
    SUM(t.population) AS total_population,
    SUM(t.median_income * t.population) AS income_weighted_sum,
    SUM(CASE WHEN t.median_income IS NOT NULL THEN t.population END) AS income_population
  FROM xwalk x
  JOIN tract_stats t ON t.geoid = x.pickup_census_tract
  GROUP BY x.area
)
SELECT
  ca.area,
  ca.community_name,
  CASE WHEN s.income_population > 0
       THEN s.income_weighted_sum / s.income_population
       ELSE NULL END AS median_household_income,
  s.total_population,
  s.tract_count,
  s.tracts_with_income,
  s.acs_year
FROM (
  -- Base: always exactly 77 community areas
  SELECT CAST(area_numbe AS INT) AS area, community AS community_name
  FROM group_04.bronze.community_areas
) ca
LEFT JOIN area_stats s ON s.area = ca.area
ORDER BY ca.area;


-- =============================================================================
-- 3) Verification — re-run after any rebuild; expected values in comments
-- =============================================================================
-- Expected: area_rows=77, sum_total_population=2670992, sum_tract_count=785,
--           sum_tracts_with_income=766, negative_incomes=0,
--           weather_rows=516, weather_distinct_dates=516, weather_nulls=0,
--           tmin_above_tmax=0
SELECT
  (SELECT COUNT(*) FROM group_04.silver.area_context) AS area_rows,
  (SELECT SUM(total_population) FROM group_04.silver.area_context) AS sum_total_population,
  (SELECT SUM(tract_count) FROM group_04.silver.area_context) AS sum_tract_count,
  (SELECT SUM(tracts_with_income) FROM group_04.silver.area_context) AS sum_tracts_with_income,
  (SELECT SUM(CASE WHEN median_household_income < 0 THEN 1 ELSE 0 END)
     FROM group_04.silver.area_context) AS negative_incomes,
  (SELECT COUNT(*) FROM group_04.silver.weather_daily) AS weather_rows,
  (SELECT COUNT(DISTINCT weather_date) FROM group_04.silver.weather_daily) AS weather_distinct_dates,
  (SELECT SUM(CASE WHEN weather_date IS NULL OR station IS NULL OR temp_max_f IS NULL
                        OR temp_min_f IS NULL OR precip_in IS NULL OR snow_in IS NULL
                        OR snow_depth_in IS NULL THEN 1 ELSE 0 END)
     FROM group_04.silver.weather_daily) AS weather_nulls,
  (SELECT SUM(CASE WHEN temp_min_f > temp_max_f THEN 1 ELSE 0 END)
     FROM group_04.silver.weather_daily) AS tmin_above_tmax;
