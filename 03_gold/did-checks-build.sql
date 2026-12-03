-- =============================================================================
-- group_04 gold: did_checks (robustness and placebo checks for the headline)
-- Sources (read-only): group_04.gold.{fact_trips, dim_area, dim_date}
-- Target (rebuilt each run): group_04.gold.did_checks
--
-- What it answers:
--   * Placebo: the same difference-in-differences run on last winter (2024-25),
--     when no area was charged. Any gap there is ordinary noise between the zones.
--   * Robustness: how the headline moves when one team rule is changed at a time.
--
-- Grain: one row per winter per rule set (2 winters x 4 rule sets = 8 rows).
-- Team rules (row "Team rules"), same as did_2x2:
--   rideshare only; new_zone vs never_charged; edge areas 22, 31, 35
--   (boundary_watch) left out; before = December 1 to 19 plus January 5
--   (20 days, holiday window left out); after = January 8 to February 28 (52 days).
-- Each other rule set changes exactly one of those rules.
--
-- Units: change columns are percent (-2.00 means -2%); did_pct_points is
--   new_zone_change_pct minus never_charged_change_pct, in percentage points.
-- Averages are SUM(trips) / number of days, never an average of averages.
--
-- Acceptance criteria (independent recompute from the raw files):
--   rule set                  2025-26 DiD   2024-25 DiD   days before/after
--   Team rules                  -0.8613       +0.5127        20 / 52
--   Edge areas kept             -1.1237       +0.3628        20 / 52
--   Holidays kept in before     +0.9632       +1.3507        36 / 52
--   After starts January 6      -1.7585       -0.5113        20 / 54
--   Team rules 2025-26 must equal did_2x2.did_pct_points.
-- =============================================================================

CREATE OR REPLACE TABLE group_04.gold.did_checks AS
WITH rules AS (
  SELECT * FROM VALUES
    (1, 'Team rules',              true,  false, false),
    (2, 'Edge areas kept',         false, false, false),
    (3, 'Holidays kept in before', true,  true,  false),
    (4, 'After starts January 6',  true,  false, true)
  AS r(rule_order, rule_set, drop_edge_areas, keep_holidays, after_from_jan6)
),
daily AS (
  SELECT d.winter, d.trip_date, d.period, d.is_holiday_window,
         a.zone_status, COALESCE(a.boundary_watch, false) AS boundary_watch,
         SUM(f.trips) AS trips
  FROM group_04.gold.fact_trips f
  JOIN group_04.gold.dim_area a ON a.area = f.area
  JOIN group_04.gold.dim_date d ON d.trip_date = f.trip_date
  WHERE f.service = 'rideshare'
    AND a.zone_status IN ('new_zone', 'never_charged')
  GROUP BY d.winter, d.trip_date, d.period, d.is_holiday_window,
           a.zone_status, COALESCE(a.boundary_watch, false)
),
sided AS (
  SELECT r.rule_order, r.rule_set, x.winter, x.zone_status, x.trip_date, x.trips,
         CASE
           WHEN x.period = 'before' AND (r.keep_holidays OR NOT x.is_holiday_window) THEN 'before'
           WHEN x.period = 'after' OR (r.after_from_jan6 AND x.period = 'transition') THEN 'after'
         END AS side
  FROM daily x
  CROSS JOIN rules r
  WHERE NOT (r.drop_edge_areas AND x.boundary_watch)
),
zone_avg AS (
  SELECT rule_order, rule_set, winter, zone_status,
         COUNT(DISTINCT CASE WHEN side = 'before' THEN trip_date END) AS before_days,
         COUNT(DISTINCT CASE WHEN side = 'after'  THEN trip_date END) AS after_days,
         SUM(CASE WHEN side = 'before' THEN trips END)
           / COUNT(DISTINCT CASE WHEN side = 'before' THEN trip_date END) AS before_avg,
         SUM(CASE WHEN side = 'after' THEN trips END)
           / COUNT(DISTINCT CASE WHEN side = 'after' THEN trip_date END) AS after_avg
  FROM sided
  WHERE side IS NOT NULL
  GROUP BY rule_order, rule_set, winter, zone_status
),
did AS (
  SELECT rule_order, rule_set, winter,
         MAX(before_days) AS before_days,
         MAX(after_days)  AS after_days,
         100 * (MAX(CASE WHEN zone_status = 'new_zone'      THEN after_avg / before_avg END) - 1) AS new_zone_change_pct,
         100 * (MAX(CASE WHEN zone_status = 'never_charged' THEN after_avg / before_avg END) - 1) AS never_charged_change_pct
  FROM zone_avg
  GROUP BY rule_order, rule_set, winter
)
SELECT rule_order,
       rule_set,
       rule_order = 1 AS is_team_rules,
       winter,
       CASE WHEN winter = '2025-26' THEN 'Fee winter (2025-26)' ELSE 'Last winter, no fee (2024-25)' END AS winter_label,
       before_days,
       after_days,
       new_zone_change_pct,
       never_charged_change_pct,
       new_zone_change_pct - never_charged_change_pct AS did_pct_points,
       -- fee winter's DiD minus last winter's DiD under the same rules; null on 2024-25 rows
       CASE WHEN winter = '2025-26' THEN
         (new_zone_change_pct - never_charged_change_pct)
         - MAX(CASE WHEN winter = '2024-25' THEN new_zone_change_pct - never_charged_change_pct END)
             OVER (PARTITION BY rule_order)
       END AS fee_minus_last_winter_points
FROM did;
