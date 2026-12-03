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
