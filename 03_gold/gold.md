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
