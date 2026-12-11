# MGTA457 Group 4 · Did Chicago's rideshare fee cut rides?

On January 6, 2026, six more Chicago neighborhoods (Uptown, Lake View, Lincoln Park, West Town, Near South Side, Hyde Park) started paying a $1.50 fee on every Uber or Lyft ride that starts or ends in the zone. We built a Databricks and Tableau pipeline to answer two questions: did rides drop, and how much did the fee raise?

**Answer: riders paid, and mostly kept riding.**

- **Did rides drop? No clear effect.** Compared with areas never charged and with last winter, the fee zone shows a dip of up to about 3.7 points, possibly none: we cannot separate it from normal noise between neighborhoods. Riders also kept taking the same kinds of trips (shared and short trips moved by under a point).
- **How much did it raise? Up to $73,800 a day**, about 49,200 charged rides × $1.50, roughly $27 million a year at the winter rate. This is our upper-bound estimate, not the City's receipts.

Team: Yash Tiwari, Jesse Miller, Marvi Basile, Leia Kawamura · UCSD MSBA, MGTA457 Business Intelligence Systems, Fall 2026

## How we compare

- **Fee zone vs areas never charged (difference-in-differences):** the 6 new fee-zone areas against the 65 areas never charged. Downtown, charged before and after, is shown as context only. The 3 edge areas on the boundary (Logan Square, Lower West Side, Douglas) are left out.
- **Before vs after:** before = December 1–19 and January 5 (20 days); after = January 8 to February 28 (52 days), from the first day the $2.73 charge shows up in the data. January 6–7 (transition) and the holiday window December 20 to January 4 are left out.
- **Placebo:** the same comparison on the same dates last winter (2024-25), when nobody was charged.
- **Trip area:** every trip belongs to its pickup area. Counting either end of the trip (how the fee is charged) is tested in `gold.robustness`.

## Repository

| Folder         | Contents                                                                                                                                                            |
| -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `01_bronze`  | `bronze-pull.py`: downloads the 10 source files (runs on a laptop; API keys from environment variables). `bronze-load.py`: loads them into group_04.bronze as text, no cleaning |
| `02_silver`  | `silver-rides-build.py`: rides (typed, both services and winters). `area-zone-build.py`: zone label per area. `silver-tables-build.sql`: area_context (Census income) and weather_daily |
| `03_gold`    | Build scripts for every gold table, each with its expected numbers; `gold.md` documents each table                                                                |
| `04_tableau` | `05_Group04_Final.twb` (final workbook, all four dashboards), `Group4_Dashboards.pdf` (static version, our fallback), the individual dashboard files, `00_Master_Template.twb`, `community_areas.geojson` for the map |
| `05_presentation` | `MGTA457_Group4_Project.pdf`: final slide deck |

## Pipeline (Databricks, catalog `group_04`)

| Layer   | What it holds                                                                                                                                                                                                                         | Size                                  |
| ------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------- |
| Bronze  | 10 raw tables kept exactly as delivered: City of Chicago trips API (rideshare and taxi, both winters, already grouped by hour, pickup and dropoff area), fee check, Census ACS tracts, tract crosswalk, NOAA weather, community areas | 9.7M hourly rows for 48M trips        |
| Silver  | `rides`, `area_zone` (zone label per area, from the $1.23 → $2.73 jump in the fee data), `area_context` (Census income and population for all 77 areas), `weather_daily`                                                     | 77 areas, 516 weather days            |
| Gold    | Star schema plus one checked table per dashboard; every calculation is done here                                                                                                                                                      | 526K fact rows = all 48,016,622 trips |
| Tableau | Four dashboards on a live Databricks connection; they read gold only, no calculations in Tableau                                                                                                                                      | 4 dashboards                          |

Silver cleaning rules: tract codes stay text so leading zeros are kept; the Census missing-value code -666666666 becomes null; averages from the API are turned into totals, so every average downstream is SUM(total) ÷ SUM(trips); trip times stay in Chicago local time.

### Gold tables

| Table                           | One row is                                                        | Used by | Script                    |
| ------------------------------- | ----------------------------------------------------------------- | ------- | ------------------------- |
| `fact_trips`                  | pickup area × date × hour × service                            | all     | `star-schema-build.sql` |
| `dim_area`                    | one community area (77)                                           | all     | `star-schema-build.sql` |
| `dim_date`                    | one date, both winters (180)                                      | all     | `star-schema-build.sql` |
| `did_2x2` | zone × before/after, winter 2025-26 (4): the headline comparison | D1 | `did-2x2-build.sql` |
| `daily_trend` | date × zone × service (1,080): rides indexed to the before average | D1 | `daily-trend-build.sql` |
| `did_checks`                  | winter × rule set (8): placebo and one-rule-at-a-time checks     | D1      | `did-checks-build.sql`  |
| `d2_share_change`             | zone × winter: short-trip and shared-ride shares                 | D2      | `d2-tables-build.sql`   |
| `d2_hourly_share`             | zone × winter × period × hour (288)                            | D2      | `d2-tables-build.sql`   |
| `area_change`                 | one community area (77): change in rides vs its own last winter   | D3      | `area-change-build.sql` |
| `fee_daily`                   | day × zone group, December 25 to January 21 (112)                | D4      | `fee-daily-build.sql`   |
| `robustness`, `fee_revenue` | other ways of counting, fake-zone test; charged rides and revenue | D1, D4  | `robustness-build.py`   |

Business rules are flags, not deletions: `is_holiday_window` and `period` in dim_date, `boundary_watch` in dim_area. The comparison tables filter on them, so every trip stays in gold and totals still match silver.

### Data checks

- `fact_trips` has one row per key, and its trips equal silver.rides for every service and winter (48,016,622 in total)
- `dim_area`: 77 areas (6 new_zone, 3 old_downtown, 68 never_charged); `dim_date`: per winter 36 before, 2 transition, 52 after days, no missing weather
- Every gold script lists its expected numbers in its header; the headline, robustness and fee numbers were also recomputed independently from the raw files
- Rerunning the scripts rebuilds the tables with the same numbers

## Dashboards (`04_tableau/05_Group04_Final.twb`)

| #  | Question                                   | Finding                                                                                                                                                        | Built by                  |
| -- | ------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------- |
| D4 | Did the fee land, and what did riders pay? | The $2.73 charge appears on January 8, only in the zone: 76% of eligible fee-zone rides that day, about 90% after, 99% by January 21; near 0% elsewhere        | Leia Kawamura             |
| D1 | Did rides drop where the fee started?      | Fee zone −0.86 points vs areas never charged; last winter +0.51 with no fee; difference −1.37, within normal noise (28% of random 6-area groups do as badly) | Yash Tiwari               |
| D2 | Which trips changed?                       | Riders in the fee zone kept taking the same kinds of trips: shared +0.86 and short −0.33 points net of last winter, both under a point; same pattern by hour  | Marvi Basile              |
| D3 | Which neighborhoods felt it most?          | All 6 fee areas fell below their own last winter, but so did 44 of the 65 others; richer areas fell further, fee or no fee                                     | Jesse Miller, Yash Tiwari |

## How to run

1. On a laptop, set `CHICAGO_APP_TOKEN` and `CENSUS_API_KEY` as environment variables, from a working folder outside the repository run `python3 <path to repo>/01_bronze/bronze-pull.py --with-prev`, and upload the files in `data/combined/` to `/Volumes/group_04/bronze/raw/`.
2. In Databricks, run the team notebooks in order: `01_bronze`, `02_silver`, `03_gold`. Start each session with `USE CATALOG group_04;`. Every script uses CREATE OR REPLACE, so a rerun gives the same result.
3. In `03_gold`, run `star-schema-build.sql` first: every other gold table reads from it. Check that each script's results match the expected numbers in its header.
4. Warm up the SQL warehouse, then open `04_tableau/05_Group04_Final.twb` in Tableau Desktop and sign in to Databricks (do not save the password in the file).
5. If Tableau asks for the map file, point it to `04_tableau/community_areas.geojson`.

## Limitations

- We measured rides, not traffic. Minutes per mile, our only traffic signal, moved the same as last winter.
- The after period (52 days) is short, and only one earlier winter is used as the placebo; weather differs between winters.
- Counting by pickup understates the fee zone: counting either end of the trip gives −2.89 points instead of −1.37, but that gap fades when the random groups come from richer areas only.
- Richer areas fell further below last winter whether or not they paid; four of the six fee areas are among the city's ten richest.
- Hyde Park's January jump (students returning) moves the fee-zone numbers in both winters.
- Fee data covers December 25 to January 21 only; revenue is an upper bound (the fee applies 6 am to 10 pm).

## Contributions

| Member        | Built                                                                                                                                                                                                                            | Reviewed                        |
| ------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------- |
| Yash Tiwari   | Bronze load; silver.rides and silver.area_zone (zone labels); gold did_checks, area_change, fee_daily, robustness and fee_revenue; Tableau master template design; D1; D3 bars and income scatter; final merged workbook; slides | D2 numbers against the raw data |
| Jesse Miller  | silver.area_context and silver.weather_daily; GitHub repository; D3 map and final D3 dashboard                                                                                                                                   |                                 |
| Marvi Basile | gold.fact_trips, dim_area, dim_date and their checks; gold.d2_share_change, d2_hourly_share and the Hyde Park check; D2; build scripts for did_2x2 and daily_trend, verified against the existing tables; master template workbook; README and gold.md documentation; draft and final submissions | D1 dashboard and numbers; slide deck; repository completeness |
| Leia Kawamura | gold.did_2x2 and daily_trend; D4                                                                                                                                                                                                 |                                 |
