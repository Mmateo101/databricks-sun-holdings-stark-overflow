-- Weekly review email: rows for the alert template in weekly_email.html.
-- Every row carries one section flag ('y' or ''): is_summary, is_p1, is_more, is_store, is_walkout.
-- The alert evaluates p1_employees (same value on every row) and always fires, so the email goes out every Thursday.
-- ${catalog} = semantic catalog (views from 08_review_list.sql); ${source} = catalog.schema with silver checks and discount events.
WITH rl AS (SELECT * FROM ${catalog}.semantic.review_list),
wk AS (SELECT max(week_start) AS w FROM rl),
pw AS (SELECT max(week_start) AS w FROM rl WHERE week_start < (SELECT w FROM wk)),
cur AS (SELECT r.* FROM rl r JOIN wk ON r.week_start = wk.w),
cnt AS (
  SELECT count_if(priority = 1) AS high, count_if(priority = 2) AS medium, count_if(priority = 3) AS watch, count(*) AS evaluated,
    (SELECT count_if(priority = 1) FROM rl WHERE week_start = (SELECT w FROM pw)) AS high_prev,
    (SELECT count_if(priority IS NOT NULL) FROM rl WHERE week_start = (SELECT w FROM pw)) AS listed_prev
  FROM cur),
p1 AS (
  SELECT row_number() OVER (ORDER BY bayes_probability DESC) AS n, * FROM cur WHERE priority = 1),
stores AS (
  SELECT location_name, count(*) AS listed, count_if(priority = 1) AS high, count_if(priority = 2) AS medium,
    row_number() OVER (ORDER BY count(*) DESC, count_if(priority = 1) DESC, count_if(priority = 2) DESC, location_name) AS n
  FROM cur WHERE priority IS NOT NULL GROUP BY location_name),
-- Walkouts (unpaid checks) per 1,000 checks in the same week; chain 90th percentile over all store-weeks with 200+ checks.
ck AS (
  SELECT location_id, date_add(business_date, -((dayofweek(business_date) + 2) % 7)) AS week_start, count(*) AS checks
  FROM ${source}.checks GROUP BY ALL),
wo AS (
  SELECT location_id, date_add(business_date, -((dayofweek(business_date) + 2) % 7)) AS week_start, count(*) AS walkouts
  FROM ${source}.discount_events WHERE discount_name = 'WALKOUT' GROUP BY ALL),
per AS (
  SELECT ck.location_id, ck.week_start, ck.checks, coalesce(wo.walkouts, 0) AS walkouts, coalesce(wo.walkouts, 0) * 1000.0 / ck.checks AS per_1000
  FROM ck LEFT JOIN wo USING (location_id, week_start) WHERE ck.checks >= 200),
p90 AS (SELECT percentile(per_1000, 0.9) AS p90 FROM per),
walk AS (
  SELECT l.location_name, per.walkouts, per.per_1000, p90.p90, row_number() OVER (ORDER BY per.per_1000 DESC) AS n
  FROM per CROSS JOIN p90 JOIN (SELECT DISTINCT location_id, location_name FROM rl) l USING (location_id)
  WHERE per.week_start = (SELECT w FROM wk) AND per.per_1000 > p90.p90),
rows AS (
  SELECT 0 AS section, 0 AS n, 'y' AS is_summary, '' AS is_p1, '' AS is_more, '' AS is_store, '' AS is_walkout,
    date_format((SELECT w FROM wk), 'MMMM d, yyyy') AS week_label,
    date_format(date_add((SELECT w FROM wk), 6), 'MMMM d, yyyy') AS week_end_label,
    CAST(high AS STRING) AS high, CAST(medium AS STRING) AS medium, CAST(watch AS STRING) AS watch,
    format_number(evaluated, 0) AS evaluated, CAST(high + medium + watch AS STRING) AS listed,
    CASE WHEN high > high_prev THEN '▲ ' || (high - high_prev) || ' vs last week' WHEN high < high_prev THEN '▼ ' || (high_prev - high) || ' vs last week'
         ELSE 'same as last week' END AS high_change,
    CASE WHEN high + medium + watch > listed_prev THEN '▲ ' || (high + medium + watch - listed_prev) || ' vs last week'
         WHEN high + medium + watch < listed_prev THEN '▼ ' || (listed_prev - high - medium - watch) || ' vs last week' ELSE 'same as last week' END AS listed_change,
    NULL AS rank, NULL AS employee_name, NULL AS location_name, NULL AS discounts, NULL AS store_usual, NULL AS trend, NULL AS reasons,
    NULL AS more_count, NULL AS store_listed, NULL AS store_high, NULL AS store_medium, NULL AS walkouts, NULL AS walkouts_per_1000, NULL AS chain_p90
  FROM cnt
  UNION ALL
  SELECT 1, n, '', 'y', '', '', '', NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL,
    CAST(n AS STRING), employee_name, location_name, format_number(100 * discount_share, 0) || '%', format_number(100 * store_discount_share, 0) || '%',
    CASE ts_status WHEN 'rising' THEN '↗ Rising' WHEN 'spike' THEN '⚡ Unusual week' ELSE initcap(replace(ts_status, '_', ' ')) END,
    reasons, NULL, NULL, NULL, NULL, NULL, NULL, NULL
  FROM p1 WHERE n <= 10
  UNION ALL
  SELECT 2, 0, '', '', 'y', '', '', NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL,
    CAST(count(*) - 10 AS STRING), NULL, NULL, NULL, NULL, NULL, NULL
  FROM p1 HAVING count(*) > 10
  UNION ALL
  SELECT 3, n, '', '', '', 'y', '', NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, location_name, NULL, NULL, NULL, NULL,
    NULL, CAST(listed AS STRING), CAST(high AS STRING), CAST(medium AS STRING), NULL, NULL, NULL
  FROM stores WHERE n <= 5
  UNION ALL
  SELECT 4, n, '', '', '', '', 'y', NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, location_name, NULL, NULL, NULL, NULL,
    NULL, NULL, NULL, NULL, CAST(walkouts AS STRING), format_number(per_1000, 1), format_number(p90, 1)
  FROM walk WHERE n <= 5)
SELECT (SELECT high FROM cnt) AS p1_employees, * EXCEPT (section, n) FROM rows ORDER BY section, n
