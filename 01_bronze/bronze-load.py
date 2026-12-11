# Databricks notebook source
# MAGIC %md
# MAGIC # T1 Load bronze
# MAGIC Loads the 10 project CSVs from the volume into group_04.bronze, one table per file.
# MAGIC Every column stays text. Adds _loaded_at and _source_file. No cleaning.
# MAGIC The volume also holds rideshare_agg.csv, taxi_agg.csv and test_pull.csv. They are not part of the project and are skipped on purpose.

# COMMAND ----------

from pyspark.sql import functions as F

CATALOG, SCHEMA = "group_04", "bronze"
RAW = "/Volumes/group_04/bronze/raw"

# file name (without .csv) -> expected row count
EXPECTED_ROWS = {
    "rideshare_agg_v2": 4335906,
    "rideshare_agg_v2_prev": 4484990,
    "taxi_agg_v2": 396199,
    "taxi_agg_v2_prev": 447489,
    "fee_check": 243367,
    "raw_trips": 1585863,
    "acs_tracts": 1332,
    "tract_xwalk": 6737,
    "weather_ohare": 516,
    "community_areas": 77,
}

# COMMAND ----------

for name in EXPECTED_ROWS:
    df = (
        spark.read
        .option("header", True)        # first line is column names
        .option("inferSchema", False)  # every column stays a string
        .csv(f"{RAW}/{name}.csv")
        .withColumn("_loaded_at", F.current_timestamp())
        .withColumn("_source_file", F.col("_metadata.file_path"))
    )
    (
        df.write
        .mode("overwrite")                # rerunnable: replaces, never appends
        .option("overwriteSchema", True)
        .saveAsTable(f"{CATALOG}.{SCHEMA}.{name}")
    )
    print("loaded", name)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Check 1: row counts match the source files

# COMMAND ----------

rows = []
for name, expected in EXPECTED_ROWS.items():
    actual = spark.table(f"{CATALOG}.{SCHEMA}.{name}").count()
    rows.append((name, expected, actual, actual == expected))
display(spark.createDataFrame(rows, "table string, expected long, actual long, ok boolean"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Check 2: trip totals match (catches shifted columns and wrong files, which row counts miss)

# COMMAND ----------

EXPECTED_TRIPS = {
    "rideshare_agg_v2": 22463246,
    "rideshare_agg_v2_prev": 22708802,
    "taxi_agg_v2": 1465742,
    "taxi_agg_v2_prev": 1378832,
}
rows = []
for name, expected in EXPECTED_TRIPS.items():
    t = spark.table(f"{CATALOG}.{SCHEMA}.{name}")
    actual = t.select(F.sum(F.col("trips").cast("long"))).first()[0]
    bad = t.filter(F.col("trips").isNotNull() & F.col("trips").cast("long").isNull()).count()
    rows.append((name, expected, actual, bad, actual == expected and bad == 0))
display(spark.createDataFrame(rows, "table string, expected_trips long, actual_trips long, non_numeric_trips long, ok boolean"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Check 3: every table holds only its own file, all columns are strings

# COMMAND ----------

for name in EXPECTED_ROWS:
    t = spark.table(f"{CATALOG}.{SCHEMA}.{name}")
    files = [r[0].split("/")[-1] for r in t.select("_source_file").distinct().collect()]
    non_string = [f.name for f in t.schema.fields if f.dataType.simpleString() != "string" and not f.name.startswith("_")]
    print(f"{name:24s} files={files} non_string_cols={non_string}")
