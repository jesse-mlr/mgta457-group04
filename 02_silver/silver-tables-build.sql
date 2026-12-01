-- =============================================================================
-- group_04 silver layer build
-- Sources (read-only, never modified): group_04.bronze.{acs_tracts, tract_xwalk,
--   weather_ohare, community_areas}
-- Targets (rebuilt atomically each run): group_04.silver.{area_context, weather_daily}
--
-- Acceptance criteria (verified 2026-12-01):
--   1) area_context: exactly 77 community areas, each with an income value or a clear NULL
--   2) weather_daily: 516 distinct weather days (2024-11-01 .. 2026-03-31)
--   3) No -666666666 ACS/NOAA sentinel values anywhere in silver
--
-- Bronze quirks handled below:
--   * acs_tracts: 22 of 1332 tracts have B19013_001E (median income) = '-666666666' -> real NULL
--   * tract_xwalk: ~7 duplicate rows per (tract, area) pair with conflicting `trips`
--     values -> deduped with DISTINCT, `trips` column ignored entirely.
--     1313 rows have NULL pickup_community_area -> excluded.
--     After dedupe: 801 tracts, each mapping to exactly ONE community area.
--   * Join key: ACS GEOID = state||county||tract (11 chars, e.g. 17031010100)
--     = tract_xwalk.pickup_census_tract
-- =============================================================================


-- =============================================================================
-- 1) silver.weather_daily  — one row per day at O'Hare (USW00094846)
--    Bronze is one row per day already; cast strings to proper types and
--    defensively NULLIF the -666666666 sentinel (none present as of 2026-12-01).
-- =============================================================================
CREATE OR REPLACE TABLE group_04.silver.weather_daily AS
SELECT
  CAST(w.date_str AS DATE)                                AS date,
  w.station,
  CAST(NULLIF(w.prcp, '-666666666') AS DOUBLE)             AS prcp,
  CAST(NULLIF(w.snow, '-666666666') AS DOUBLE)             AS snowfall,
  CAST(NULLIF(w.snwd, '-666666666') AS DOUBLE)             AS snow_depth,
  CAST(NULLIF(w.tmax, '-666666666') AS DOUBLE)             AS temp_max,
  CAST(NULLIF(w.tmin, '-666666666') AS DOUBLE)             AS temp_min
FROM (
  SELECT DATE AS date_str, STATION AS station, PRCP AS prcp, SNOW AS snow,
         SNWD AS snwd, TMAX AS tmax, TMIN AS tmin
  FROM group_04.bronze.weather_ohare
  WHERE DATE IS NOT NULL
) w;


-- =============================================================================
-- 2) silver.area_context — 77 community areas with income and population
--    Income per area = population-weighted mean of tract median incomes
--    (SUM(income*pop) / SUM(pop)) over tracts with valid income; sentinel
--    tracts are excluded from the weights. Areas with no valid-income tracts
--    would get a NULL via the CASE guard.
-- =============================================================================
CREATE OR REPLACE TABLE group_04.silver.area_context AS
WITH xwalk AS (
  -- One row per tract: each mapped tract belongs to exactly one community area
  SELECT DISTINCT
    pickup_census_tract AS geoid,
    CAST(pickup_community_area AS INT) AS area_number
  FROM group_04.bronze.tract_xwalk
  WHERE pickup_community_area IS NOT NULL
    AND pickup_census_tract IS NOT NULL
),
tract_stats AS (
  -- Clean ACS values; -666666666 sentinel becomes a real NULL
  SELECT
    a.state || a.county || a.tract AS geoid,
    CAST(a.acs_year AS INT) AS acs_year,
    CASE WHEN a.B19013_001E = '-666666666' THEN NULL
         ELSE CAST(a.B19013_001E AS DOUBLE) END AS median_income,
    CASE WHEN a.B01003_001E = '-666666666' THEN NULL
         ELSE CAST(a.B01003_001E AS DOUBLE) END AS population
  FROM group_04.bronze.acs_tracts a
),
area_stats AS (
  SELECT
    x.area_number,
    MAX(t.acs_year)   AS acs_year,
    COUNT(*)         AS tract_count,
    SUM(CASE WHEN t.median_income IS NOT NULL THEN 1 ELSE 0 END) AS tracts_with_income,
    SUM(t.population) AS total_population,
    SUM(t.median_income * t.population) AS income_weighted_sum,
    SUM(CASE WHEN t.median_income IS NOT NULL THEN t.population END) AS income_population
  FROM xwalk x
  JOIN tract_stats t ON t.geoid = x.geoid
  GROUP BY x.area_number
)
SELECT
  ca.area_number,
  ca.community_name,
  s.acs_year,
  s.tract_count,
  s.tracts_with_income,
  s.total_population,
  CASE WHEN s.income_population > 0
       THEN s.income_weighted_sum / s.income_population
       ELSE NULL END AS median_household_income
FROM (
  -- Base table: always exactly 77 areas, even if a join key ever goes missing
  SELECT CAST(area_numbe AS INT) AS area_number, community AS community_name
  FROM group_04.bronze.community_areas
) ca
LEFT JOIN area_stats s ON s.area_number = ca.area_number
ORDER BY ca.area_number;


-- =============================================================================
-- 3) Verification — re-run after any rebuild; expected values in comments
-- =============================================================================
-- Expected: area_rows=77, area_distinct=77, areas_with_income=77, areas_with_null_income=0,
--           area_sentinels=0, min_income≈16990, max_income≈158658,
--           weather_rows=516, weather_distinct_dates=516,
--           weather_min=2024-11-01, weather_max=2026-03-31, weather_sentinels=0
SELECT
  (SELECT COUNT(*) FROM group_04.silver.area_context) AS area_rows,
  (SELECT COUNT(DISTINCT area_number) FROM group_04.silver.area_context) AS area_distinct,
  (SELECT SUM(CASE WHEN median_household_income IS NOT NULL THEN 1 ELSE 0 END)
     FROM group_04.silver.area_context) AS areas_with_income,
  (SELECT SUM(CASE WHEN median_household_income IS NULL THEN 1 ELSE 0 END)
     FROM group_04.silver.area_context) AS areas_with_null_income,
  (SELECT SUM(CASE WHEN median_household_income = -666666666 THEN 1 ELSE 0 END)
     FROM group_04.silver.area_context) AS area_sentinels,
  (SELECT ROUND(MIN(median_household_income)) FROM group_04.silver.area_context) AS min_income,
  (SELECT ROUND(MAX(median_household_income)) FROM group_04.silver.area_context) AS max_income,
  (SELECT COUNT(*) FROM group_04.silver.weather_daily) AS weather_rows,
  (SELECT COUNT(DISTINCT date) FROM group_04.silver.weather_daily) AS weather_distinct_dates,
  (SELECT MIN(date) FROM group_04.silver.weather_daily) AS weather_min,
  (SELECT MAX(date) FROM group_04.silver.weather_daily) AS weather_max,
  (SELECT SUM(CASE WHEN prcp = -666666666 OR snowfall = -666666666 OR snow_depth = -666666666
                        OR temp_max = -666666666 OR temp_min = -666666666 THEN 1 ELSE 0 END)
     FROM group_04.silver.weather_daily) AS weather_sentinels;
