This is the gold layer.

## did_checks

Built by `03_gold/did-checks-build.sql` from fact_trips, dim_area and dim_date. Eight rows: two winters times four rule sets.

Why it exists: the headline (-0.86 points) only means something next to two checks.
* Placebo: the same comparison on last winter (2024-25), when no area was charged. Any gap there is ordinary noise between the zones.
* Robustness: the headline when one team rule is changed at a time (edge areas kept, holidays kept in the before average, after period from January 6).

Columns: rule_order, rule_set, is_team_rules, winter, winter_label, before_days, after_days, new_zone_change_pct, never_charged_change_pct, did_pct_points, fee_minus_last_winter_points (fee winter minus last winter under the same rules, empty on 2024-25 rows). Change columns are in percent (-2.00 means -2%).

The "Team rules" row for 2025-26 equals did_2x2.did_pct_points. Expected values, recomputed independently from the raw files:

| Rule set | 2025-26 | 2024-25 (no fee) |
|---|---|---|
| Team rules | -0.86 | +0.51 |
| Edge areas kept | -1.12 | +0.36 |
| Holidays kept in before | +0.96 | +1.35 |
| After starts January 6 | -1.76 | -0.51 |

## area_change

Built by `03_gold/area-change-build.sql` from fact_trips, dim_area and dim_date. One row per community area (77 rows), rideshare, pickup area. Feeds dashboard 3.

Why it exists: dashboard 3 needs each area's change in trips next to the same area's change last winter. Computing that in Tableau would make a key number nobody checked.

Columns: area, area_name, zone_status, boundary_watch, in_comparison (the 71 areas the zone comparison uses), is_airport_area (O'Hare and Garfield Ridge, which holds Midway), median_household_income, income_group, total_population, before_trips, after_trips, before_avg_daily_trips, after_avg_daily_trips, change_pct, last_winter_before_avg_daily_trips, last_winter_after_avg_daily_trips, last_winter_change_pct, change_vs_last_winter_points. Change columns are in percent (-4.76 means -4.76%).

Checked against an independent recompute from the raw files for all 77 areas. Summing before_trips and after_trips over the in_comparison areas gives did_2x2's numbers: new_zone -2.00%, never_charged -1.14%.

Map outlines: `04_tableau/community_areas.geojson` (City of Chicago, 77 shapes). Relate it to this table on area = INT([area_numbe]); area_numbe is stored as text.

## Star schema: fact_trips, dim_area, dim_date

Built by `03_gold/star-schema-build.sql` from silver.rides, silver.area_zone, silver.area_context and silver.weather_daily. Every other gold table reads from these three.

* `fact_trips`: one row per pickup area × date × hour × service. Measures are additive totals (trips, short_trips, shared_trips, total_fare, total_paid, total_extra, total_miles, total_seconds, total_tip, total_tolls); averages are total ÷ trips.
* `dim_area`: one row per community area (77): zone_status, boundary_watch, median_household_income, total_population, income_group (quartile, 1 = lowest).
* `dim_date`: one row per date, December 1 to February 28, both winters (180): day_of_week, is_weekend, winter, period (before / transition / after), is_holiday_window, temp_max_f, snow_in.

Checked: one row per key; trips equal silver for every service and winter (48,016,622 in total); 6 new_zone, 3 old_downtown, 68 never_charged areas; per winter 36 before, 2 transition, 52 after days; no missing weather.

## d2_share_change and d2_hourly_share

Built by `03_gold/d2-tables-build.sql` from fact_trips, dim_area and dim_date, with the team rules. Feed dashboard 2.

Why they exist: dashboard 2 asks whether the fee changed the kind of trips people took. The shares and their changes are computed here so Tableau only displays them.

* `d2_share_change`: one row per zone × winter. Columns: short_share_before, short_share_after, shared_share_before, shared_share_after (fractions), short_change_pts, shared_change_pts (after minus before, in percentage points).
* `d2_hourly_share`: one row per zone × winter × period × hour (288 rows). hour_share = share of that period's trips starting in that hour; it sums to 1 for each zone, winter and period.

| Change (points)   | new_zone 2025-26 | new_zone 2024-25 | never_charged 2025-26 | never_charged 2024-25 |
| ----------------- | ---------------- | ---------------- | --------------------- | --------------------- |
| Short-trip share  | +2.34            | +3.13            | +1.29                 | +1.75                 |
| Shared-ride share | +0.43            | +0.84            | -1.20                 | +0.07                 |

Robustness: Hyde Park's January jump (students returning) inflates fee-zone changes in both winters. Without it, the shared-ride gap vs last winter is +1.38 points instead of +0.86, and the short-trip gap -0.63 instead of -0.33 (last check in the script).

## fee_daily

Built by `03_gold/fee-daily-build.sql` from bronze.fee_check and dim_area. One row per day per zone group (new_zone, old_downtown, never_charged, with boundary_watch marking the edge areas), December 25, 2025 to January 21, 2026: 112 rows. fee_check was only pulled for those 28 days. Feeds dashboard 4.

Why it exists: it is the proof of where and when the fee landed. Every rideshare trip pays a city charge of $1.23 outside the zone and $2.73 inside it; the share is measured among trips at exactly those two amounts (other amounts are airport and other mixed charges).

Columns: trip_date, zone_status, boundary_watch, fee_charged (true from January 8), trips, trips_at_1_23, trips_at_2_73, share_at_2_73_pct (percent, 98.70 means 98.7%). Filter boundary_watch = false to match the comparison tables.

What it shows: nobody paid $2.73 on January 6 or 7. On January 8 the fee zone jumps to 76.24% and reaches 98.70% by January 21; areas never charged stay under 1%.

Checked against an independent recompute from the raw file: row count, dates, trips at each charge for all four groups, and seven daily shares (Saturday, December 5, 2026: pass).

## robustness and fee_revenue

Built by `03_gold/robustness-build.py` (a Databricks notebook) from silver.rides, dim_area and dim_date. silver.rides keeps both the pickup and the dropoff area, which the other gold tables do not.

Why they exist: the fee is charged when a ride starts or ends in the zone, but our comparison tables count trips by pickup area only, and the fee zone is richer than most areas never charged. These tables show how the headline holds up when either of those is handled, and how often six random never-charged areas look as bad as the real fee zone (the "fake-zone" test, 3,000 draws, fixed seed).

robustness (8 rows): check_order, check_name, fee_winter_gap_points, last_winter_gap_points, fee_minus_last_winter_points, fake_zone_share_as_low, fake_zone_p05, fake_zone_p95 (percentage points).

| Check | Fee minus last winter (points) | Fake zones as low |
|---|---|---|
| Team headline: pickup area, all never-charged areas | -1.37 | 28% |
| Pickup area, 3 nearest-income areas per fee area | +0.91 | |
| Either end of the trip, all never-charged areas | -2.89 | 5% |
| Either end, airports left out | -3.54 | |
| Either end, single rides only | -3.69 | |
| Either end, never-charged areas with income of $75,000 or more | -1.24 | |
| Either end, 3 nearest-income areas per fee area | -3.52 | |
| Either end, fake zones drawn only from areas with income of $75,000 or more | -2.89 | 30% |

Reading: a small dip, at most about 3%, that we cannot separate from normal differences between neighborhoods, especially richer ones.

fee_revenue (1 row): charged_single_rides_per_day (49,182: single rides from January 8 to February 28 with an end in the new zone and no end downtown, which already paid), fee_dollars (1.50), fee_dollars_per_day (73,772), fee_dollars_per_year_at_winter_rate (about 26.9 million). Assumes dropoffs in the zone are charged, as the ordinance says; fee_daily only proves pickups.

Checked against an independent recompute from the raw files (Monday, December 7, 2026: 17 of 17 pass).
