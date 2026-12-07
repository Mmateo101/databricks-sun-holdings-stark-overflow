# Weekly review list

The last task of the weekly Job, `build_review_list`, joins the two models into the list HR reviews every week.
Code: `src/models/build_review_list.py` and `src/models/review_list.sql`.

| Source | Question it answers |
|---|---|
| Bayesian model (`scenario_week_history`) | Is this employee discounting more than their store, this week? |
| Time series (`ts_employee_week`, `ts_employee_period`) | Is this employee changing against their own history? |

## Priority

| Priority | Rule |
|---|---|
| **1 · High** | Top 5 % of the week in the Bayesian model **and** rising or an unusual week in the time series |
| **2 · Medium** | One of the two: top 5 % in the Bayesian model, or rising in the time series |
| **3 · Watch** | Top 10 % in the Bayesian model, or one unusual week in the time series |

The percentile is computed within each week among employees with usable evidence. The table also keeps the
reference probability and a **plausible range**: the minimum and maximum across the scenarios where a violation means
more discounting (odds multiplier ≥ 2), leaving out the scenarios that contradict the model.

## Reasons in plain words

Each row has a `reasons` sentence, for example:

> Discounts on 37% of checks vs 13% usual at the store (top 1% this week). Rising against their own history.
> Checks with a discount and a void 27.5x their usual (4 vs 0.1 expected); fully comped checks 7.5x their usual (8 vs 1.1 expected).

Time series reasons list the indicators at least 1.5 times their expected count with a surprise below 5 %.
When a week is rising or unusual but no single indicator passes that filter, the reason names the main driver
(for example "Mainly voided items").

## Multi-week periods

Low-volume employees are evaluated by the time series every 2 or 4 weeks, and those rows are labeled with the
period's first week. The review list spreads each period's status and reasons over every week it covers, so those
employees are not shown as `not_evaluated` in the other weeks. Partial edge weeks are left out, and if two periods
overlap the newer one wins.

## Output tables (model schema)

| Table | Grain |
|---|---|
| `review_list_week` | employee × week: names, scores, time series status, priority, reasons |
| `review_list_runs` | one row per Job run: latest week and how many employees per priority |

A priority means **review first**, not proof of fraud. Thresholds are percentiles and alarm rates, not reviewed outcomes.

## Ask Genie

The Genie space **Applebee's Weekly Review List** lets HR ask about the list in Spanish or English without SQL.

| Object | What it holds |
|---|---|
| `semantic.review_list` | `review_list_week` of the latest completed run, plus `priority_label` (High, Medium, Watch, Not listed) |
| `semantic.review_signals` | Time series detail per employee, week and indicator: observed, expected, `times_usual`, `surprise`, `cusum_share_of_threshold`. Multi-week periods are repeated on every week they cover |

Both views pick the newest completed run from `review_list_runs`, so the space follows the Wednesday Job with no changes.

Set up (SQL in `src/transformations/gold/semantic/08_review_list.sql`, space in `genie_review_space.py`):

```bash
export DATABRICKS_WAREHOUSE_ID=<SQL warehouse id> DATABRICKS_CONFIG_PROFILE=<your CLI profile>
python src/transformations/run_sql.py src/transformations/gold/semantic/08_review_list.sql \
  --var catalog=applebees_semantic --var source=applebees_semantic.<model schema>
python src/transformations/gold/semantic/genie_review_space.py validate
python src/transformations/gold/semantic/genie_review_space.py create      # or: update <space id>
```

Example questions:
- ¿Quiénes están en prioridad alta esta semana y por qué?
- ¿Por qué este empleado aparece tantas semanas en la lista?
- Which restaurants have the most employees on the list this week?
- Why are the high priority employees rising? Show the time series signals.

Genie repeats that a priority means review first, not proof of fraud.
