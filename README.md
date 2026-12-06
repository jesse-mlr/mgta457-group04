# MGTA457 Group 4 · Chicago rideshare fee

**Did the January 2026 rideshare fee in Chicago change how people ride?**

Riders paid the $1.50 fee and mostly kept riding. Trips in the fee zone dipped a little compared with the rest of the city and with last winter, but the dip is about the size of normal noise between neighborhoods, so we cannot say the fee reduced rides. Congestion, the primary goal, did not measurably improve. The fee did bring in money, roughly $74K a day, which was the secondary goal.

Team: Jesse Miller, Leia Kawamura, Marvi Basile, Yash Tiwari · UCSD MSBA, Business Intelligence Systems, Winter 2026

## How we compare

- **Fee zone vs areas never charged:** the 6 new fee-zone areas against the 65 never-charged areas. Old downtown is shown as context only; the 3 boundary-watch areas (Logan Square, Lower West Side, Douglas) are left out.
- **Before vs after:** before = December 1–19 and January 5 (20 days); after = January 8 to February 28 (52 days). January 6–7 (transition) and the holiday window December 20 to January 4 are excluded.
- **This winter vs last winter:** the same calendar in winter 2024-25 shows what a normal January looks like.

## Pipeline (Databricks, catalog `group_04`)

```
City of Chicago trips, weather, area data
        │
   bronze   raw files as loaded (volume /Volumes/group_04/bronze/raw/)
        │
   silver   cleaned and typed: rides, area_zone, area_context, weather_daily
        │
   gold     star schema + dashboard tables, all calculations done here
        │
   Tableau  dashboards read gold tables only, no calculations in Tableau
```

| Notebook      | What it does                               | Owner                                              |
| ------------- | ------------------------------------------ | -------------------------------------------------- |
| `01_bronze` | [TODO: load raw files]                     | [TODO]                                             |
| `02_silver` | [TODO: clean, type, label zones]           | [TODO]                                             |
| `03_gold`   | Star schema, dashboard tables, data checks | Marvi Basile (fact and dimensions), [TODO: others] |

### Gold tables

| Table                    | One row is                             | Used by |
| ------------------------ | -------------------------------------- | ------- |
| `gold.fact_trips`      | pickup area × date × hour × service | all     |
| `gold.dim_area`        | one community area (77)                | all     |
| `gold.dim_date`        | one date, both winters (180)           | all     |
| `gold.d2_share_change` | zone × winter                         | D2      |
| `gold.d2_hourly_share` | zone × winter × period × hour       | D2      |
| `gold.fee_daily`       | day × zone, December 25 to January 21 | D4      |
| [TODO: D1 / D3 tables]   |                                        |         |

### Data checks (run at the end of `03_gold`)

- Grain is unique in `fact_trips`
- Silver and gold trip totals are equal (48,016,622 trips across both winters and services)
- Every fact key exists in its dimension
- 77 areas and 180 dates, no missing weather

## Dashboards (Tableau, folder `04_tableau`)

| #  | Question                        | Finding                                                                                                           | Owner        |
| -- | ------------------------------- | ----------------------------------------------------------------------------------------------------------------- | ------------ |
| D4 | Did the fee actually land?      | $2.73 charges appear on January 8, only in the zone                                                               | [TODO]       |
| D1 | Did the number of rides change? | Rides barely moved compared with last winter                                                                      | [TODO]       |
| D2 | Which trips changed?            | Riders kept taking the same kinds of trips: short and shared shares stayed within 1 point of last winter's change | Marvi Basile |
| D3 | Which neighborhoods?            | Fee areas dipped, but so did most others; richer areas dipped more either way                                     | [TODO]       |

## How to run

1. In Databricks, run the notebooks in order: `01_bronze`, `02_silver`, `03_gold`. Each starts with `USE CATALOG group_04;` and uses CREATE OR REPLACE, so a rerun gives the same result.
2. Check the data-check cells at the end of `03_gold` before opening Tableau.
3. Open the merged workbook in `04_tableau` with Tableau Desktop and sign in to the Databricks SQL warehouse (do not save the password in the file).
4. If Tableau asks for the map file, point it to `04_tableau/community_areas.geojson`.

## Limitations

- The after period (52 days) is short, and the before period (20 days) is shorter.
- Only one earlier winter is used as the normal-winter comparison, and weather differs between winters.
- Hyde Park's January jump (students returning) inflates fee-zone changes in both winters.
- [TODO: limitations from D1, D3, D4]

## Contributions

See `CONTRIBUTIONS.md` [TODO: or list here who did what].
