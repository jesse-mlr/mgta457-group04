# Databricks notebook source
# MAGIC %md
# MAGIC # T2 Zone labels: silver.area_zone
# MAGIC One row per community area (77). Labels each area new_zone, old_downtown or never_charged from the fee evidence in bronze.fee_check.
# MAGIC
# MAGIC **Method.** Every rideshare trip carries a base city charge. Outside the fee zone it is $1.23; inside it is $2.73 (the $1.50 fee on top). Other amounts in fee_check are mixed charges (airport, other taxes) and say nothing about the zone, so we keep only trips at exactly $1.23 or $2.73 and ask: what share of them paid $2.73?
# MAGIC
# MAGIC * **Before** = December 25, 2025 to January 5, 2026. **After** = January 8 to January 21, 2026 (team pick: January 6 and 7 are transition days; in the data nobody, not even the Loop, paid $2.73 on those two days).
# MAGIC * **old_downtown**: share at $2.73 before is at least 0.3 (it was already charged).
# MAGIC * **new_zone**: below 0.3 before, at least 0.3 after.
# MAGIC * **never_charged**: below 0.3 in both.
# MAGIC * **first_day_charged** (new_zone only): first day on or after January 6 with a daily share of at least 0.3.
# MAGIC * **boundary_watch** (extra column, not in the contract): never_charged areas whose share on January 20 and 21 is at least 0.15. Their edges may be starting to be charged at the very end of the data, which could leak the fee into the comparison group after January 21.
# MAGIC
# MAGIC **Why 0.3 is safe.** The labels are identical for any cutoff from 0.15 to 0.5 (the robustness cell below shows it). Charged areas sit at 0.66 to 0.99 after; uncharged areas never exceed 0.13.

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE OR REPLACE TABLE group_04.silver.area_zone AS
# MAGIC WITH base AS (
# MAGIC   -- keep only the two base-charge amounts; cast text to real types once
# MAGIC   SELECT
# MAGIC     CAST(pickup_community_area AS INT)        AS area,
# MAGIC     TO_DATE(SUBSTR(trip_date, 1, 10))         AS d,       -- local date, no time zone conversion
# MAGIC     CAST(additional_charges AS DECIMAL(10,2)) AS charge,
# MAGIC     CAST(trips AS BIGINT)                     AS trips
# MAGIC   FROM group_04.bronze.fee_check
# MAGIC   WHERE pickup_community_area IS NOT NULL
# MAGIC     AND CAST(additional_charges AS DECIMAL(10,2)) IN (1.23, 2.73)
# MAGIC ),
# MAGIC periods AS (
# MAGIC   SELECT *,
# MAGIC     CASE WHEN d <= DATE'2026-01-05' THEN 'before'
# MAGIC          WHEN d >= DATE'2026-01-08' THEN 'after' END AS period   -- January 6 and 7 get null
# MAGIC   FROM base
# MAGIC ),
# MAGIC shares AS (
# MAGIC   SELECT area,
# MAGIC     SUM(CASE WHEN period = 'before' AND charge = 2.73 THEN trips ELSE 0 END)
# MAGIC       / NULLIF(SUM(CASE WHEN period = 'before' THEN trips ELSE 0 END), 0) AS share_273_before,
# MAGIC     SUM(CASE WHEN period = 'after' AND charge = 2.73 THEN trips ELSE 0 END)
# MAGIC       / NULLIF(SUM(CASE WHEN period = 'after' THEN trips ELSE 0 END), 0)  AS share_273_after,
# MAGIC     SUM(CASE WHEN period = 'before' THEN trips ELSE 0 END) AS base_trips_before,
# MAGIC     SUM(CASE WHEN period = 'after'  THEN trips ELSE 0 END) AS base_trips_after
# MAGIC   FROM periods
# MAGIC   GROUP BY area
# MAGIC ),
# MAGIC daily AS (
# MAGIC   SELECT area, d, SUM(CASE WHEN charge = 2.73 THEN trips ELSE 0 END) / SUM(trips) AS daily_share
# MAGIC   FROM base
# MAGIC   GROUP BY area, d
# MAGIC ),
# MAGIC first_day AS (
# MAGIC   SELECT area, MIN(d) AS first_day
# MAGIC   FROM daily
# MAGIC   WHERE d >= DATE'2026-01-06' AND daily_share >= 0.3
# MAGIC   GROUP BY area
# MAGIC ),
# MAGIC tail AS (
# MAGIC   -- share on the last two days of the fee data, pooled
# MAGIC   SELECT area,
# MAGIC     SUM(CASE WHEN charge = 2.73 THEN trips ELSE 0 END) / SUM(trips) AS share_273_tail
# MAGIC   FROM base
# MAGIC   WHERE d IN (DATE'2026-01-20', DATE'2026-01-21')
# MAGIC   GROUP BY area
# MAGIC ),
# MAGIC areas AS (
# MAGIC   SELECT CAST(area_numbe AS INT) AS area, INITCAP(community) AS area_name
# MAGIC   FROM group_04.bronze.community_areas
# MAGIC ),
# MAGIC labeled AS (
# MAGIC   SELECT a.area, a.area_name,
# MAGIC     s.share_273_before, s.share_273_after, s.base_trips_before, s.base_trips_after,
# MAGIC     f.first_day, t.share_273_tail,
# MAGIC     CASE WHEN s.share_273_before >= 0.3 THEN 'old_downtown'
# MAGIC          WHEN s.share_273_after  >= 0.3 THEN 'new_zone'
# MAGIC          ELSE 'never_charged' END AS zone_status
# MAGIC   FROM areas a
# MAGIC   LEFT JOIN shares    s ON s.area = a.area
# MAGIC   LEFT JOIN first_day f ON f.area = a.area
# MAGIC   LEFT JOIN tail      t ON t.area = a.area
# MAGIC )
# MAGIC SELECT
# MAGIC   area,
# MAGIC   area_name,
# MAGIC   zone_status,
# MAGIC   ROUND(share_273_before, 4) AS share_273_before,
# MAGIC   ROUND(share_273_after, 4)  AS share_273_after,
# MAGIC   CASE WHEN zone_status = 'new_zone' THEN first_day END AS first_day_charged,
# MAGIC   (zone_status = 'never_charged' AND COALESCE(share_273_tail, 0) >= 0.15) AS boundary_watch,
# MAGIC   base_trips_before,
# MAGIC   base_trips_after
# MAGIC FROM labeled
# MAGIC ORDER BY area

# COMMAND ----------

# MAGIC %md
# MAGIC ## Done-when check: 77 areas, exactly one label each

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT
# MAGIC   COUNT(*)                                             AS rows,
# MAGIC   COUNT(DISTINCT area)                                 AS distinct_areas,
# MAGIC   SUM(CASE WHEN zone_status IS NULL THEN 1 ELSE 0 END) AS missing_label,
# MAGIC   SUM(CASE WHEN share_273_before IS NULL OR share_273_after IS NULL THEN 1 ELSE 0 END) AS missing_share,
# MAGIC   SUM(CASE WHEN zone_status = 'new_zone'      THEN 1 ELSE 0 END) AS new_zone,
# MAGIC   SUM(CASE WHEN zone_status = 'old_downtown'  THEN 1 ELSE 0 END) AS old_downtown,
# MAGIC   SUM(CASE WHEN zone_status = 'never_charged' THEN 1 ELSE 0 END) AS never_charged
# MAGIC FROM group_04.silver.area_zone
# MAGIC -- expect 77, 77, 0, 0, 6, 3, 68

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT area, area_name, zone_status, share_273_before, share_273_after, first_day_charged, boundary_watch
# MAGIC FROM group_04.silver.area_zone
# MAGIC WHERE zone_status <> 'never_charged' OR boundary_watch
# MAGIC ORDER BY zone_status, share_273_after DESC
# MAGIC -- expect new_zone: 3 Uptown, 6 Lake View, 7 Lincoln Park, 24 West Town, 33 Near South Side, 41 Hyde Park (all first charged January 8)
# MAGIC -- expect old_downtown: 8 Near North Side, 28 Near West Side, 32 Loop
# MAGIC -- expect boundary_watch: 22 Logan Square, 31 Lower West Side, 35 Douglas

# COMMAND ----------

# MAGIC %md
# MAGIC ## Robustness: do the labels depend on the 0.3 cutoff?

# COMMAND ----------

from pyspark.sql import functions as F

z = spark.table("group_04.silver.area_zone")
rows = []
for th in [0.15, 0.2, 0.3, 0.4, 0.5, 0.6]:
    lab = z.select(
        "area",
        F.when(F.col("share_273_before") >= th, "old_downtown")
         .when(F.col("share_273_after") >= th, "new_zone")
         .otherwise("never_charged").alias("label"),
    )
    new = sorted(r.area for r in lab.filter("label = 'new_zone'").collect())
    old = sorted(r.area for r in lab.filter("label = 'old_downtown'").collect())
    rows.append((th, str(new), str(old)))
display(spark.createDataFrame(rows, "cutoff double, new_zone_areas string, old_downtown_areas string"))
# expect identical rows from 0.15 to 0.5; at 0.6 Near West Side (28) flips to new_zone because it was only partly charged before

# COMMAND ----------

# MAGIC %md
# MAGIC ## Evidence chart for Q&A: daily share at $2.73, by zone

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT TO_DATE(SUBSTR(f.trip_date, 1, 10)) AS trip_date, z.zone_status,
# MAGIC   SUM(CASE WHEN CAST(f.additional_charges AS DECIMAL(10,2)) = 2.73 THEN CAST(f.trips AS BIGINT) ELSE 0 END)
# MAGIC     / SUM(CAST(f.trips AS BIGINT)) AS share_273
# MAGIC FROM group_04.bronze.fee_check f
# MAGIC JOIN group_04.silver.area_zone z ON z.area = CAST(f.pickup_community_area AS INT)
# MAGIC WHERE CAST(f.additional_charges AS DECIMAL(10,2)) IN (1.23, 2.73)
# MAGIC GROUP BY 1, 2
# MAGIC ORDER BY 1, 2
# MAGIC -- plot as a line chart: x = trip_date, y = share_273, series = zone_status
