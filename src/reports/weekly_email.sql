-- Weekly review email: the alert needs a query to evaluate. It returns how many high priority employees the latest
-- week has; the condition (>= 0) is always true, so the email goes out every Thursday. The email itself has no data:
-- it links to the dashboards and the Genie space.
SELECT count_if(priority = 1) AS p1_employees
FROM ${catalog}.semantic.review_list
WHERE week_start = (SELECT max(week_start) FROM ${catalog}.semantic.review_list)
