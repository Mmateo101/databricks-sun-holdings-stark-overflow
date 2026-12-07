"""Genie space for the weekly review list (views from 08_review_list.sql).

python src/transformations/gold/semantic/genie_review_space.py validate   -> runs every example and benchmark SQL on the warehouse
python src/transformations/gold/semantic/genie_review_space.py json       -> writes serialized_review_space.json next to this file
python src/transformations/gold/semantic/genie_review_space.py create     -> creates the space (needs DATABRICKS_WAREHOUSE_ID)
python src/transformations/gold/semantic/genie_review_space.py update ID  -> replaces the definition of an existing space
"""
import os
import json
import subprocess
import sys
import uuid
from pathlib import Path

C = os.environ.get("DATABRICKS_CATALOG", "applebees_semantic")
TITLE = "Applebee's Weekly Review List"
DESCRIPTION = ("Ask who is on this week's review list and why: priorities, reasons, restaurants, trends and the "
               "time series signals behind each employee. A priority means review first, not proof of fraud.")

TABLES = [f"{C}.semantic.review_list", f"{C}.semantic.review_signals"]

LATEST = f"(SELECT max(week_start) FROM {C}.semantic.review_list)"

INSTRUCTIONS = """\
Context: every week a Job scores each employee of Sun Holdings' Applebee's restaurants with two models and builds a review list for HR.
- Bayesian network: compares the employee with the other employees of the same store (bayes_probability, bayes_percentile, plausible range).
- Time series: compares the employee with their own history (ts_status: rising = sustained increase, spike = one unusual week).
Weeks run Thursday to Wednesday; week_start is the Thursday.

Priorities (column priority / priority_label):
- 1 High: top 5 % of the week in the Bayesian network AND rising or spike in the time series.
- 2 Medium: one of the two (top 5 %, or rising).
- 3 Watch: top 10 %, or a spike.
- NULL / Not listed: not on the list that week.
A priority means "review first". It is never proof of fraud; say so when you list people.

Rules:
- "This week", "the latest week" or no date means the latest week: week_start = (SELECT max(week_start) FROM semantic.review_list).
- "On the list" means priority IS NOT NULL.
- To explain why someone is on the list, show the reasons column first. For more detail use review_signals for the same employee_id and week_start: times_usual (2 = twice their usual), surprise (below 0.05 is unusual) and cusum_share_of_threshold (1 or more = rising).
- Show discount_share, store_discount_share, bayes_probability and bayes_percentile as percentages with one decimal.
- Use employee_name and location_name in answers; keep employee_id only to join the two views.
- The data comes from the latest completed Job run (model_run_id); do not mix runs.
- Answer in the language of the question (Spanish or English).
"""

EXAMPLES = [
    ("Who is high priority this week?",
     f"SELECT employee_name, location_name, reasons, bayes_probability, discount_share, store_discount_share, ts_status\n"
     f"FROM {C}.semantic.review_list\nWHERE week_start = {LATEST} AND priority = 1\nORDER BY bayes_probability DESC"),
    ("How many employees are on the list by priority this week?",
     f"SELECT priority, priority_label, count(*) AS employees\nFROM {C}.semantic.review_list\n"
     f"WHERE week_start = {LATEST} AND priority IS NOT NULL\nGROUP BY ALL\nORDER BY priority"),
    ("How has the number of employees per priority changed week by week?",
     f"SELECT week_start, count_if(priority = 1) AS high, count_if(priority = 2) AS medium, count_if(priority = 3) AS watch\n"
     f"FROM {C}.semantic.review_list\nGROUP BY week_start\nORDER BY week_start"),
    ("Which restaurants have the most employees on the list this week?",
     f"SELECT location_name, count(*) AS employees_listed, count_if(priority = 1) AS high, count_if(priority = 2) AS medium\n"
     f"FROM {C}.semantic.review_list\nWHERE week_start = {LATEST} AND priority IS NOT NULL\nGROUP BY ALL\n"
     f"ORDER BY high DESC, medium DESC, employees_listed DESC\nLIMIT 10"),
    ("Which employees were on the list in the most weeks?",
     f"SELECT employee_name, location_name, count(*) AS weeks_listed, count_if(priority = 1) AS weeks_high, max(week_start) AS last_week\n"
     f"FROM {C}.semantic.review_list\nWHERE priority IS NOT NULL\nGROUP BY ALL\nORDER BY weeks_high DESC, weeks_listed DESC\nLIMIT 20"),
    ("Why are the high priority employees of this week rising? Show the time series signals.",
     f"SELECT r.employee_name, r.location_name, s.indicator, s.observed, s.expected, s.times_usual, s.surprise, s.cusum_share_of_threshold\n"
     f"FROM {C}.semantic.review_list r\nJOIN {C}.semantic.review_signals s USING (employee_id, week_start)\n"
     f"WHERE r.week_start = {LATEST} AND r.priority = 1 AND s.evaluable\nORDER BY r.employee_name, s.cusum_share_of_threshold DESC"),
    ("How many employees this week are flagged by the Bayesian network, the time series or both?",
     f"SELECT CASE WHEN bayes_percentile >= 0.95 AND ts_status IN ('rising', 'spike') THEN 'Both'\n"
     f"            WHEN bayes_percentile >= 0.95 THEN 'Bayesian network only'\n"
     f"            WHEN ts_status IN ('rising', 'spike') THEN 'Time series only' ELSE 'Neither' END AS flagged_by,\n"
     f"  count(*) AS employees\nFROM {C}.semantic.review_list\nWHERE week_start = {LATEST}\nGROUP BY ALL\nORDER BY employees DESC"),
    ("Which indicator drives most of the rising employees this week?",
     f"SELECT ts_top_driver, count(*) AS employees\nFROM {C}.semantic.review_list\n"
     f"WHERE week_start = {LATEST} AND ts_status = 'rising'\nGROUP BY ALL\nORDER BY employees DESC"),
]

SAMPLE_QUESTIONS = [
    "¿Quiénes están en prioridad alta esta semana y por qué?",
    "¿Qué restaurantes tienen más empleados en la lista esta semana?",
    "¿Cómo ha cambiado el número de empleados por prioridad semana a semana?",
    "¿Qué empleados han aparecido en la lista más semanas?",
    "Why are the high priority employees rising?",
]

BENCHMARKS = [
    ("How many employees are high priority this week?",
     f"SELECT count(*) AS high FROM {C}.semantic.review_list WHERE week_start = {LATEST} AND priority = 1"),
    ("How many employees are on the list this week?",
     f"SELECT count(*) AS listed FROM {C}.semantic.review_list WHERE week_start = {LATEST} AND priority IS NOT NULL"),
    ("What is the latest week of the review list?",
     f"SELECT max(week_start) AS latest_week FROM {C}.semantic.review_list"),
    ("How many weeks does the review list cover?",
     f"SELECT count(DISTINCT week_start) AS weeks FROM {C}.semantic.review_list"),
]


def _id():
    return uuid.uuid4().hex


def serialized_space():
    space = {
        "version": 1,
        "config": {"sample_questions": [{"id": _id(), "question": [q]} for q in SAMPLE_QUESTIONS]},
        "data_sources": {"tables": [{"identifier": t} for t in sorted(TABLES)]},
        "instructions": {
            "text_instructions": [{"id": _id(), "content": [INSTRUCTIONS]}],
            "example_question_sqls": [{"id": _id(), "question": [q], "sql": [s]} for q, s in EXAMPLES],
        },
        "benchmarks": {"questions": [
            {"id": _id(), "question": [q], "answer": [{"format": "SQL", "content": [s]}]} for q, s in BENCHMARKS]},
    }
    for section in (space["config"]["sample_questions"], space["instructions"]["text_instructions"],
                    space["instructions"]["example_question_sqls"], space["benchmarks"]["questions"]):
        section.sort(key=lambda x: x["id"])
    return space


def api(method, path, body):
    cmd = ["databricks", "api", method, path, "--json", json.dumps(body)]
    if os.environ.get("DATABRICKS_CONFIG_PROFILE"):
        cmd += ["--profile", os.environ["DATABRICKS_CONFIG_PROFILE"]]
    return json.loads(subprocess.run(cmd, capture_output=True, text=True, check=True).stdout)


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["validate"]:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from run_sql import execute
        for kind, items in (("example", EXAMPLES), ("benchmark", BENCHMARKS)):
            for q, s in items:
                rows = execute(s)
                print(f"OK {kind}: {q} -> {len(rows)} rows; first: {rows[0] if rows else None}")
    elif args == ["json"]:
        out = Path(__file__).with_name("serialized_review_space.json")
        out.write_text(json.dumps(serialized_space(), indent=1, ensure_ascii=False))
        print(f"wrote {out}")
    elif args == ["create"]:
        body = {"title": TITLE, "description": DESCRIPTION, "warehouse_id": os.environ["DATABRICKS_WAREHOUSE_ID"],
                "serialized_space": json.dumps(serialized_space())}
        print(api("post", "/api/2.0/genie/spaces", body).get("space_id"))
    elif len(args) == 2 and args[0] == "update":
        body = {"title": TITLE, "description": DESCRIPTION, "serialized_space": json.dumps(serialized_space())}
        print(api("patch", f"/api/2.0/genie/spaces/{args[1]}", body).get("space_id"))
    else:
        print(__doc__)
