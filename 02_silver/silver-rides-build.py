# Databricks notebook source
# MAGIC %md
# MAGIC # T3 Silver rides: silver.rides
# MAGIC Stacks rideshare and taxi for both winters. One row per pickup area x dropoff area x date x hour x service x shared.
# MAGIC
# MAGIC * Text becomes real types here, once. Dates keep their local value (no time zone conversion).
# MAGIC * Every `avg_` column becomes a total (`trips * avg_x`), so nobody downstream averages averages.
# MAGIC * Blank pickup or dropoff areas stay as null. Gold decides how to treat them.
# MAGIC * Beyond the contract: `total_tip` (both services) and `total_tolls` (taxi only; null for rideshare because the rideshare files have no tolls column). Cheap to keep, and dashboard 4 can use them for "what riders paid".
# MAGIC * Totals are DOUBLE: Tableau-friendly, and float error is far below a cent at these sizes.

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE OR REPLACE TABLE group_04.silver.rides AS
# MAGIC WITH stacked AS (
# MAGIC   -- same column list, same order, in all four branches
# MAGIC   SELECT trip_date, trip_hour, pickup_community_area, dropoff_community_area, shared_trip_authorized,
# MAGIC          trips, short_trips, avg_fare, avg_total, avg_extra, avg_miles, avg_seconds, avg_tip,
# MAGIC          CAST(NULL AS STRING) AS avg_tolls, 'rideshare' AS service, '2025-26' AS winter
# MAGIC   FROM group_04.bronze.rideshare_agg_v2
# MAGIC   UNION ALL
# MAGIC   SELECT trip_date, trip_hour, pickup_community_area, dropoff_community_area, shared_trip_authorized,
# MAGIC          trips, short_trips, avg_fare, avg_total, avg_extra, avg_miles, avg_seconds, avg_tip,
# MAGIC          CAST(NULL AS STRING) AS avg_tolls, 'rideshare' AS service, '2024-25' AS winter
# MAGIC   FROM group_04.bronze.rideshare_agg_v2_prev
# MAGIC   UNION ALL
# MAGIC   SELECT trip_date, trip_hour, pickup_community_area, dropoff_community_area, 'false' AS shared_trip_authorized,
# MAGIC          trips, short_trips, avg_fare, avg_total, avg_extra, avg_miles, avg_seconds, avg_tip,
# MAGIC          avg_tolls, 'taxi' AS service, '2025-26' AS winter
# MAGIC   FROM group_04.bronze.taxi_agg_v2
# MAGIC   UNION ALL
# MAGIC   SELECT trip_date, trip_hour, pickup_community_area, dropoff_community_area, 'false' AS shared_trip_authorized,
# MAGIC          trips, short_trips, avg_fare, avg_total, avg_extra, avg_miles, avg_seconds, avg_tip,
# MAGIC          avg_tolls, 'taxi' AS service, '2024-25' AS winter
# MAGIC   FROM group_04.bronze.taxi_agg_v2_prev
# MAGIC ),
# MAGIC typed AS (
# MAGIC   SELECT
# MAGIC     TO_DATE(SUBSTR(trip_date, 1, 10))        AS trip_date,
# MAGIC     CAST(trip_hour AS INT)                   AS trip_hour,
# MAGIC     CAST(pickup_community_area AS INT)       AS pickup_area,
# MAGIC     CAST(dropoff_community_area AS INT)      AS dropoff_area,
# MAGIC     service,
# MAGIC     CAST(shared_trip_authorized AS BOOLEAN)  AS shared,
# MAGIC     winter,
# MAGIC     CAST(trips AS BIGINT)                    AS trips,
# MAGIC     CAST(short_trips AS BIGINT)              AS short_trips,
# MAGIC     CAST(avg_fare AS DOUBLE)                 AS avg_fare,
# MAGIC     CAST(avg_total AS DOUBLE)                AS avg_total,
# MAGIC     CAST(avg_extra AS DOUBLE)                AS avg_extra,
# MAGIC     CAST(avg_miles AS DOUBLE)                AS avg_miles,
# MAGIC     CAST(avg_seconds AS DOUBLE)              AS avg_seconds,
# MAGIC     CAST(avg_tip AS DOUBLE)                  AS avg_tip,
# MAGIC     CAST(avg_tolls AS DOUBLE)                AS avg_tolls
# MAGIC   FROM stacked
# MAGIC )
# MAGIC SELECT
# MAGIC   trip_date, trip_hour, pickup_area, dropoff_area, service, shared, winter,
# MAGIC   trips,
# MAGIC   short_trips,
# MAGIC   trips * avg_fare    AS total_fare,
# MAGIC   trips * avg_total   AS total_paid,
# MAGIC   trips * avg_extra   AS total_extra,
# MAGIC   trips * avg_miles   AS total_miles,
# MAGIC   trips * avg_seconds AS total_seconds,
# MAGIC   trips * avg_tip     AS total_tip,
# MAGIC   trips * avg_tolls   AS total_tolls
# MAGIC FROM typed

# COMMAND ----------

# MAGIC %md
# MAGIC ## Done-when check 1: trips per source file match the dictionary

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT service, winter, COUNT(*) AS rows, SUM(trips) AS trips,
# MAGIC   CASE
# MAGIC     WHEN service = 'rideshare' AND winter = '2025-26' THEN SUM(trips) = 22463246 AND COUNT(*) = 4335906
# MAGIC     WHEN service = 'rideshare' AND winter = '2024-25' THEN SUM(trips) = 22708802 AND COUNT(*) = 4484990
# MAGIC     WHEN service = 'taxi'      AND winter = '2025-26' THEN SUM(trips) = 1465742  AND COUNT(*) = 396199
# MAGIC     WHEN service = 'taxi'      AND winter = '2024-25' THEN SUM(trips) = 1378832  AND COUNT(*) = 447489
# MAGIC   END AS ok
# MAGIC FROM group_04.silver.rides
# MAGIC GROUP BY service, winter
# MAGIC ORDER BY service, winter

# COMMAND ----------

# MAGIC %md
# MAGIC ## Check 2: no value lost in the type casts
# MAGIC Keys and counts must never be null. Some source rows have trips but blank price averages (all four files together: 15,470 trips, at most 0.06% of a file). Their totals stay null on purpose: too few to bias any average, and a 0 would be a false price.

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT service, winter,
# MAGIC   SUM(CASE WHEN trip_date IS NULL OR trip_hour IS NULL OR shared IS NULL THEN 1 ELSE 0 END) AS bad_keys,
# MAGIC   SUM(CASE WHEN trips IS NULL OR short_trips IS NULL THEN 1 ELSE 0 END)                     AS bad_counts,
# MAGIC   SUM(CASE WHEN total_fare IS NULL THEN trips ELSE 0 END)                                   AS trips_without_fare,
# MAGIC   MIN(trip_date) AS first_date, MAX(trip_date) AS last_date,
# MAGIC   MIN(trip_hour) AS min_hour,   MAX(trip_hour) AS max_hour
# MAGIC FROM group_04.silver.rides
# MAGIC GROUP BY service, winter
# MAGIC ORDER BY service, winter
# MAGIC -- expect bad_keys = 0 and bad_counts = 0 everywhere
# MAGIC -- expect trips_without_fare: rideshare 2024-25 = 2,216; rideshare 2025-26 = 13,034; taxi 2024-25 = 180; taxi 2025-26 = 40
# MAGIC -- expect dates December 1 to February 28 in each winter; hours 0 to 23

# COMMAND ----------

# MAGIC %md
# MAGIC ## Check 3: grain is unique (one row per key)

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT COUNT(*) AS rows,
# MAGIC   COUNT(DISTINCT trip_date, trip_hour, COALESCE(pickup_area, -1), COALESCE(dropoff_area, -1), service, shared) AS distinct_keys
# MAGIC FROM group_04.silver.rides
# MAGIC -- expect rows = distinct_keys = 9,664,584. If not, the source summaries have duplicate keys and C must SUM, never pick one row.

# COMMAND ----------

# MAGIC %md
# MAGIC ## Check 4: unknown pickup areas (gold decides how to treat them)

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT service, winter,
# MAGIC   ROUND(100 * SUM(CASE WHEN pickup_area IS NULL THEN trips ELSE 0 END) / SUM(trips), 1) AS pct_trips_no_pickup
# MAGIC FROM group_04.silver.rides
# MAGIC GROUP BY service, winter
# MAGIC ORDER BY service, winter
# MAGIC -- expect about 9% rideshare, about 3% taxi

# COMMAND ----------

# MAGIC %md
# MAGIC ## Check 5: totals reproduce the source averages (weighted)

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT 'silver' AS src, ROUND(SUM(total_fare) / SUM(trips), 4) AS avg_fare
# MAGIC FROM group_04.silver.rides WHERE service = 'rideshare' AND winter = '2025-26'
# MAGIC UNION ALL
# MAGIC SELECT 'bronze', ROUND(SUM(CAST(trips AS BIGINT) * CAST(avg_fare AS DOUBLE)) / SUM(CAST(trips AS BIGINT)), 4)
# MAGIC FROM group_04.bronze.rideshare_agg_v2
# MAGIC -- expect the same number twice
