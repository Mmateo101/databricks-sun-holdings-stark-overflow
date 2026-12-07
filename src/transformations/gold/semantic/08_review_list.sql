-- Weekly review list for Genie: two views over the latest completed run of the weekly Job.
-- ${source} is the model output schema (catalog.schema) that holds review_list_week, review_list_runs and ts_employee_period.
-- The views always read the newest completed run, so Genie follows the Wednesday Job without changes.

CREATE OR REPLACE VIEW ${catalog}.semantic.review_list (
  week_start COMMENT 'First day of the fraud week (weeks run Thursday to Wednesday).',
  employee_id COMMENT 'Employee ID.',
  employee_name COMMENT 'Employee name.',
  location_id COMMENT 'Restaurant ID.',
  location_name COMMENT 'Restaurant name.',
  priority COMMENT '1 = high, 2 = medium, 3 = watch, NULL = not on the list this week. A priority means review first, never proof of fraud.',
  priority_label COMMENT 'High, Medium, Watch or Not listed.',
  bayes_probability COMMENT 'Bayesian network probability that the week is a policy violation, under the reference assumptions (0 to 1).',
  bayes_percentile COMMENT 'Percentile of bayes_probability among all employees that week (0 to 1). 0.95 or more = top 5 %.',
  bayes_plausible_min COMMENT 'Lowest probability across the plausible model assumptions.',
  bayes_plausible_max COMMENT 'Highest probability across the plausible model assumptions.',
  checks COMMENT 'Checks the employee closed that week.',
  discounted_checks COMMENT 'Checks with at least one discount applied by the employee.',
  discount_share COMMENT 'discounted_checks / checks (0 to 1).',
  store_discount_share COMMENT 'Usual share of discounted checks at the same restaurant (0 to 1).',
  ts_status COMMENT 'Time series against the employee''s own history: rising, spike, stable, falling, insufficient_history or not_evaluated.',
  ts_top_driver COMMENT 'Indicator that moved the most in the time series: discount_frequency, full_comp, discount_void or voids.',
  reasons COMMENT 'Why the employee is on the list, in plain words.',
  model_run_id COMMENT 'Job run that produced the list.'
) COMMENT 'Weekly review list (latest completed run): one row per employee, restaurant and week, with priority and reasons. Combines the Bayesian network (employee vs. their store) and the time series (employee vs. their own history).'
AS
WITH latest AS (
  SELECT model_run_id FROM ${source}.review_list_runs WHERE status = 'completed' ORDER BY completed_at DESC LIMIT 1)
SELECT w.week_start, w.employee_id, w.employee_name, w.location_id, w.location_name, w.priority,
  CASE w.priority WHEN 1 THEN 'High' WHEN 2 THEN 'Medium' WHEN 3 THEN 'Watch' ELSE 'Not listed' END AS priority_label,
  w.bayes_probability, w.bayes_percentile, w.bayes_plausible_min, w.bayes_plausible_max,
  w.checks, w.discounted_checks, w.discount_share, w.store_discount_share,
  w.ts_status, w.ts_top_driver, w.reasons, w.model_run_id
FROM ${source}.review_list_week w JOIN latest USING (model_run_id);

CREATE OR REPLACE VIEW ${catalog}.semantic.review_signals (
  week_start COMMENT 'Fraud week (Thursday to Wednesday). Multi-week periods are repeated on every week they cover.',
  period_start COMMENT 'First week of the time series period.',
  period_weeks COMMENT 'Length of the period: 1, 2 or 4 weeks (low-volume employees are evaluated over longer periods).',
  employee_id COMMENT 'Employee ID.',
  indicator COMMENT 'Discounts, Fully comped checks, Checks with a discount and a void, or Voided items.',
  observed COMMENT 'What the employee did in the period (count).',
  expected COMMENT 'What was expected from the store pattern and the employee''s own history (count).',
  times_usual COMMENT 'observed / expected. 2 means twice their usual.',
  surprise COMMENT 'Probability of seeing this much or more by chance (lower = more unusual). Below 0.05 is unusual.',
  cusum_share_of_threshold COMMENT 'Accumulated evidence of a sustained rise as a share of the alarm threshold. 1 or more = rising.',
  evaluable COMMENT 'False when there is not enough history to judge the period.',
  model_run_id COMMENT 'Job run that produced the values.'
) COMMENT 'Time series detail behind the review list (latest completed run): one row per employee, week and indicator. Use it to explain why an employee is rising or had an unusual week.'
AS
WITH latest AS (
  SELECT model_run_id FROM ${source}.review_list_runs WHERE status = 'completed' ORDER BY completed_at DESC LIMIT 1),
p AS (
  SELECT t.* FROM ${source}.ts_employee_period t JOIN latest USING (model_run_id))
SELECT explode(sequence(week_start, date_add(week_start, 7 * (CAST(period_weeks AS INT) - 1)), INTERVAL 1 WEEK)) AS week_start,
  week_start AS period_start, period_weeks, employee_id,
  CASE indicator WHEN 'discount_frequency' THEN 'Discounts' WHEN 'full_comp' THEN 'Fully comped checks'
                 WHEN 'discount_void' THEN 'Checks with a discount and a void' ELSE 'Voided items' END AS indicator,
  observed, round(expected, 2) AS expected, round(observed / nullif(expected, 0), 2) AS times_usual,
  round(surprise_up, 4) AS surprise, round(cusum_up / nullif(threshold, 0), 2) AS cusum_share_of_threshold,
  evaluable, model_run_id
FROM p;
