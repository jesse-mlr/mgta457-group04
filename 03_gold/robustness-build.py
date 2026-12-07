# Databricks notebook source
# MAGIC %md
# MAGIC # T11: robustness checks and fee revenue (final document, D1 and D4)
# MAGIC Builds two small gold tables from silver.rides, dim_area and dim_date, then checks every number against an independent recompute from the raw files (Saturday, December 5, 2026).
# MAGIC * **gold.robustness**: the headline under other ways of counting. Pickup area (our tables) vs either end of the trip (how the fee is charged), income-matched comparison groups, and a fake-zone test (how often 6 random never-charged areas do as badly).
# MAGIC * **gold.fee_revenue**: rides per day that paid the new $1.50 and the dollars that adds up to.
# MAGIC
# MAGIC Team rules throughout: rideshare; before = December 1 to 19 plus January 5 (20 days); after = January 8 to February 28 (52 days); edge areas 22, 31, 35 and downtown left out of both groups. Units: percent and percentage points.
# MAGIC
# MAGIC **Result, Monday, December 7, 2026: PASS (17 of 17, failures-only table empty).** Pickup headline -1.37 (28% of fake zones as low); either end -2.89 (5%); income-matched -1.24 to -3.52; fee revenue 49,182 charged single rides and $73,772 a day.

# COMMAND ----------

import random, math
from collections import defaultdict
from pyspark.sql import functions as F

G = "group_04.gold"
area = spark.table(f"{G}.dim_area").select("area", "zone_status", "boundary_watch", "median_household_income").collect()
NEW = {r.area for r in area if r.zone_status == "new_zone"}
DT = {r.area for r in area if r.zone_status == "old_downtown"}
EDGE = {r.area for r in area if r.boundary_watch}
NEVER = {r.area for r in area if r.zone_status == "never_charged" and not r.boundary_watch}
INC = {r.area: r.median_household_income for r in area}
AIR = {56, 76}

dates = spark.table(f"{G}.dim_date").select(
    "trip_date", "winter",
    F.when((F.col("period") == "before") & ~F.col("is_holiday_window"), "before")
     .when(F.col("period") == "after", "after").alias("side")).filter("side IS NOT NULL")
DAYS = {(r.winter, r.side): r.n for r in dates.groupBy("winter", "side").agg(F.count("*").alias("n")).collect()}

P = defaultdict(float)  # (winter, side, shared, pickup, dropoff) -> trips; unknown area = 0
for r in (spark.table("group_04.silver.rides").filter("service = 'rideshare'").drop("winter")
          .join(dates, "trip_date")
          .groupBy("winter", "side", "shared", F.coalesce("pickup_area", F.lit(0)).alias("pa"),
                   F.coalesce("dropoff_area", F.lit(0)).alias("da"))
          .agg(F.sum("trips").alias("t")).collect()):
    P[(r.winter, r.side, bool(r.shared), r.pa, r.da)] += r.t
W = ("2025-26", "2024-25")

def change(w, sel, shared=None):
    t = {"before": 0.0, "after": 0.0}
    for (ww, sd, sh, pa, da), v in P.items():
        if ww == w and (shared is None or sh == shared) and sel(pa, da):
            t[sd] += v
    return 100 * ((t["after"] / DAYS[(w, "after")]) / (t["before"] / DAYS[(w, "before")]) - 1)

def pickup(T, C):
    return (lambda pa, da: pa in T), (lambda pa, da: pa in C)

def either_end(T, C, drop=frozenset()):
    bad = DT | EDGE | set(drop) | {0}
    tr = lambda pa, da: ((pa in T or da in T) and pa not in bad and da not in bad
                         and (pa in T or pa in C) and (da in T or da in C))
    return tr, (lambda pa, da: pa in C and da in C)

def gaps(sets, shared=None):
    tr, ct = sets
    g = {w: change(w, tr, shared) - change(w, ct, shared) for w in W}
    return g["2025-26"], g["2024-25"], g["2025-26"] - g["2024-25"]

# fake-zone test: 6 random never-charged areas play the fee zone (real fee-zone trips dropped)
PT = defaultdict(float)
for (w, sd, sh, pa, da), v in P.items():
    if pa in NEVER and da in NEVER:
        PT[(w, sd, pa, da)] += v
def fake_triple(T, C):
    acc = defaultdict(float)
    for (w, sd, pa, da), v in PT.items():
        if pa in T or da in T:
            if (pa in T or pa in C) and (da in T or da in C):
                acc[(w, sd, "t")] += v
        elif pa in C and da in C:
            acc[(w, sd, "c")] += v
    ch = lambda w, g: 100 * ((acc[(w, "after", g)] / DAYS[(w, "after")]) / (acc[(w, "before", g)] / DAYS[(w, "before")]) - 1)
    return (ch(W[0], "t") - ch(W[0], "c")) - (ch(W[1], "t") - ch(W[1], "c"))
def fake_zone_share(pool, actual, n=3000, seed=7):
    random.seed(seed)
    vals = sorted(fake_triple(set(f), NEVER - set(f)) for f in (random.sample(pool, 6) for _ in range(n)))
    return sum(v <= actual for v in vals) / n, vals[n // 20], vals[-(n // 20) - 1]

rich75 = {a for a in NEVER if INC[a] >= 75000}
near3 = {c for a in NEW for c in sorted(NEVER, key=lambda c: (abs(INC[c] - INC[a]), c))[:3]}
CHECKS = [
    (1, "Team headline: pickup area, all never-charged areas", pickup(NEW, NEVER), None, None),
    (2, "Pickup area, 3 nearest-income never-charged areas per fee area", pickup(NEW, near3), None, None),
    (3, "Either end of the trip (how the fee is charged), all never-charged areas", either_end(NEW, NEVER), None, None),
    (4, "Either end, airports (O'Hare, Midway) left out", either_end(NEW, NEVER - AIR, AIR), None, None),
    (5, "Either end, single rides only (the ones that pay $1.50)", either_end(NEW, NEVER), False, None),
    (6, "Either end, never-charged areas with income of $75,000 or more", either_end(NEW, rich75, NEVER - rich75), None, None),
    (7, "Either end, 3 nearest-income never-charged areas per fee area", either_end(NEW, near3, NEVER - near3), None, None),
]
out = []
for order, name, sets, shared, pool in CHECKS:
    f, l, t = gaps(sets, shared)
    share = lo = hi = None
    if order == 3:   # fake zones drawn from all 65 never-charged areas, either-end count
        share, lo, hi = fake_zone_share(sorted(NEVER), t)
    out.append((order, name, f, l, t, share, lo, hi))
# row 8: same either-end result, but fake zones drawn only from richer never-charged areas
f3, l3, t3 = out[2][2:5]
s8, lo8, hi8 = fake_zone_share(sorted(rich75), t3)
out.append((8, "Either end, fake zones drawn only from never-charged areas with income of $75,000 or more",
            f3, l3, t3, s8, lo8, hi8))
# the pickup headline's fake-zone share, on the pickup count
A = defaultdict(float)
for (w, sd, sh, pa, da), v in P.items():
    if pa in NEVER: A[(w, sd, pa)] += v
def pick_triple(T, C):
    ch = lambda w, g: 100 * ((sum(A[(w, "after", a)] for a in g) / DAYS[(w, "after")]) / (sum(A[(w, "before", a)] for a in g) / DAYS[(w, "before")]) - 1)
    return (ch(W[0], T) - ch(W[0], C)) - (ch(W[1], T) - ch(W[1], C))
random.seed(7)
pv = sorted(pick_triple(f, [a for a in NEVER if a not in f]) for f in (random.sample(sorted(NEVER), 6) for _ in range(20000)))
out[0] = out[0][:5] + (sum(v <= out[0][4] for v in pv) / len(pv), pv[len(pv) // 20], pv[-(len(pv) // 20) - 1])

spark.createDataFrame(out, "check_order int, check_name string, fee_winter_gap_points double, last_winter_gap_points double, "
                           "fee_minus_last_winter_points double, fake_zone_share_as_low double, fake_zone_p05 double, fake_zone_p95 double"
                      ).write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{G}.robustness")

# revenue: single rides after January 8 with an end in the new zone and no end downtown (downtown already paid)
rev = sum(v for (w, sd, sh, pa, da), v in P.items()
          if w == "2025-26" and sd == "after" and not sh and (pa in NEW or da in NEW) and pa not in DT and da not in DT)
per_day = rev / DAYS[("2025-26", "after")]
spark.createDataFrame([(per_day, 1.50, per_day * 1.50, per_day * 1.50 * 365)],
                      "charged_single_rides_per_day double, fee_dollars double, fee_dollars_per_day double, fee_dollars_per_year_at_winter_rate double"
                      ).write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{G}.fee_revenue")
display(spark.table(f"{G}.robustness").orderBy("check_order"))
display(spark.table(f"{G}.fee_revenue"))

# COMMAND ----------

rows = []
def add(check, want, got, ok):
    rows.append((check, str(want), str(got), bool(ok)))
def close(a, b, tol=0.01):
    return a is not None and b is not None and abs(float(a) - float(b)) <= tol

add("days before / after, both winters", "20 / 52", f"{DAYS[(W[0],'before')]} / {DAYS[(W[0],'after')]}, {DAYS[(W[1],'before')]} / {DAYS[(W[1],'after')]}",
    all(DAYS[(w, 'before')] == 20 and DAYS[(w, 'after')] == 52 for w in W))
add("area groups (new / downtown / edge / never)", "6 / 3 / 3 / 65", f"{len(NEW)} / {len(DT)} / {len(EDGE)} / {len(NEVER)}",
    (len(NEW), len(DT), len(EDGE), len(NEVER)) == (6, 3, 3, 65))
add("nearest-income comparison areas", 11, len(near3), len(near3) == 11)
add("never-charged areas with income >= $75,000", 21, len(rich75), len(rich75) == 21)

# Independent recompute from data/combined (rideshare_agg_v2, rideshare_agg_v2_prev), Saturday, December 5, 2026
EXPECTED = {  # check_order: (fee winter gap, last winter gap, fee minus last winter)
    1: (-0.86, 0.51, -1.37), 2: (1.36, 0.45, 0.91), 3: (-2.97, -0.09, -2.89), 4: (-2.81, 0.73, -3.54),
    5: (-5.54, -1.85, -3.69), 6: (1.51, 2.75, -1.24), 7: (0.11, 3.63, -3.52)}
got = {r.check_order: r for r in spark.table(f"{G}.robustness").collect()}
for k, (f, l, t) in EXPECTED.items():
    r = got.get(k)
    vals = None if r is None else (round(r.fee_winter_gap_points, 2), round(r.last_winter_gap_points, 2), round(r.fee_minus_last_winter_points, 2))
    add(f"check {k}: fee winter gap, last winter gap, fee minus last winter", (f, l, t), vals,
        r is not None and close(r.fee_winter_gap_points, f, 0.015) and close(r.last_winter_gap_points, l, 0.015) and close(r.fee_minus_last_winter_points, t, 0.015))
add("rows", 8, len(got), len(got) == 8)
for k, want, tol in ((1, 0.282, 0.005), (3, 0.052, 0.005), (8, 0.302, 0.005)):
    r = got.get(k)
    add(f"check {k}: share of fake zones as low (seeded; small differences are sampling)", want,
        None if r is None or r.fake_zone_share_as_low is None else round(r.fake_zone_share_as_low, 3),
        r is not None and close(r.fake_zone_share_as_low, want, tol))
rv = spark.table(f"{G}.fee_revenue").first()
add("charged single rides per day (after period)", 49182, round(rv.charged_single_rides_per_day), close(rv.charged_single_rides_per_day, 49182, 1))
add("fee dollars per day", 73772, round(rv.fee_dollars_per_day), close(rv.fee_dollars_per_day, 73772, 2))
display(spark.createDataFrame(rows, "check string, expected string, actual string, ok boolean"))

# COMMAND ----------

# MAGIC %md
# MAGIC Failures only (empty table = everything passed).

# COMMAND ----------

display(spark.createDataFrame(rows, "check string, expected string, actual string, ok boolean").filter("NOT ok"))
