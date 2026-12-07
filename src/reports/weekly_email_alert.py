"""Weekly review email as a Databricks SQL alert with an HTML template (no SMTP credentials needed).

The alert runs weekly_email.sql every Thursday after the Wednesday Job and always fires, so the formatted email in
weekly_email.html goes out every week. The template uses the alert's {{#QUERY_RESULT_ROWS}} loop; each row carries a
section flag (is_summary, is_p1, is_more, is_store, is_walkout).

Environment:
  DATABRICKS_CONFIG_PROFILE   CLI profile
  DATABRICKS_WAREHOUSE_ID     SQL warehouse
  WEEKLY_EMAIL_TO             comma-separated recipient emails (workspace users)
  WEEKLY_EMAIL_SLACK          optional notification destination id (Slack) to also receive the alert
  DATABRICKS_HOST_URL         workspace URL, for the dashboard and Genie buttons
  REVIEW_DASHBOARD_ID, REVIEW_GENIE_SPACE_ID

python src/reports/weekly_email_alert.py preview out.html  -> runs the query and renders the email locally
python src/reports/weekly_email_alert.py create            -> creates the alert, prints its id
python src/reports/weekly_email_alert.py update ALERT_ID   -> replaces query, template, schedule and recipients
"""
import html
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CATALOG = os.environ.get("DATABRICKS_CATALOG", "applebees_semantic")
SOURCE = os.environ.get("WEEKLY_EMAIL_SOURCE", f"{CATALOG}.silver")
NAME = "Stack Overflow · Weekly review email"
SUBJECT = "Applebee's weekly review list: {{QUERY_RESULT_VALUE}} high priority employees"
SCHEDULE = {"quartz_cron_schedule": "0 0 9 ? * THU", "timezone_id": "America/Monterrey"}


def query():
    sql = (HERE / "weekly_email.sql").read_text(encoding="utf-8")
    sql = "\n".join(l for l in sql.splitlines() if not l.strip().startswith("--"))
    return sql.replace("${catalog}", CATALOG).replace("${source}", SOURCE).strip()


def template():
    host = os.environ.get("DATABRICKS_HOST_URL", "").rstrip("/")
    page = (HERE / "weekly_email.html").read_text(encoding="utf-8")
    page = page.replace("__DASHBOARD_URL__", f"{host}/dashboardsv3/{os.environ.get('REVIEW_DASHBOARD_ID', '')}/published")
    return page.replace("__GENIE_URL__", f"{host}/genie/rooms/{os.environ.get('REVIEW_GENIE_SPACE_ID', '')}")


def api(method, path, body=None):
    cmd = ["databricks", "api", method, path]
    if body is not None:
        cmd += ["--json", json.dumps(body)]
    if os.environ.get("DATABRICKS_CONFIG_PROFILE"):
        cmd += ["--profile", os.environ["DATABRICKS_CONFIG_PROFILE"]]
    out = subprocess.run(cmd, capture_output=True, text=True)
    if out.returncode:
        raise RuntimeError(out.stderr or out.stdout)
    return json.loads(out.stdout or "{}")


def alert_body():
    subscriptions = [{"user_email": e.strip()} for e in os.environ.get("WEEKLY_EMAIL_TO", "").split(",") if e.strip()]
    if os.environ.get("WEEKLY_EMAIL_SLACK"):
        subscriptions.append({"destination_id": os.environ["WEEKLY_EMAIL_SLACK"]})
    if not subscriptions:
        raise ValueError("Set WEEKLY_EMAIL_TO (and optionally WEEKLY_EMAIL_SLACK)")
    return {
        "display_name": NAME,
        "query_text": query(),
        "warehouse_id": os.environ["DATABRICKS_WAREHOUSE_ID"],
        "custom_summary": SUBJECT,
        "custom_description": template(),
        "evaluation": {
            "source": {"name": "p1_employees", "aggregation": "MAX", "display": "p1_employees"},
            "comparison_operator": "GREATER_THAN_OR_EQUAL",
            "threshold": {"value": {"double_value": 0}},
            "empty_result_state": "TRIGGERED",
            # Fire on every weekly evaluation, not only when the state changes.
            "notification": {"notify_on_ok": False, "retrigger_seconds": 3600, "subscriptions": subscriptions},
        },
        "schedule": SCHEDULE,
    }


def render(page, rows):
    """Minimal Mustache (sections and escaped variables), enough to preview the template."""
    def run(text, ctx):
        def section(m):
            key, inner = m.group(1), m.group(2)
            value = ctx.get(key)
            if isinstance(value, list):
                return "".join(run(inner, {**ctx, **row}) for row in value)
            return run(inner, ctx) if value not in (None, "", False, []) else ""
        prev = None
        while prev != text:
            prev = text
            text = re.sub(r"\{\{#(\w+)\}\}((?:(?!\{\{#\1\}\}).)*?)\{\{/\1\}\}", section, text, flags=re.S)
        return re.sub(r"\{\{(\w+)\}\}", lambda m: html.escape(str(ctx.get(m.group(1)) or "")), text)
    return run(page, {"QUERY_RESULT_ROWS": rows})


def preview(out):
    result = api("post", "/api/2.0/sql/statements", {"warehouse_id": os.environ["DATABRICKS_WAREHOUSE_ID"],
                                                      "statement": query(), "wait_timeout": "50s"})
    cols = [c["name"] for c in result["manifest"]["schema"]["columns"]]
    rows = [dict(zip(cols, r)) for r in result["result"]["data_array"]]
    subject = SUBJECT.replace("{{QUERY_RESULT_VALUE}}", str(rows[0]["p1_employees"]))
    Path(out).write_text(f"<!-- Subject: {html.escape(subject)} -->\n" + render(template(), rows), encoding="utf-8")
    print(f"wrote {out} ({len(rows)} rows); subject: {subject}")


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) == 2 and args[0] == "preview":
        preview(args[1])
    elif args == ["create"]:
        print(api("post", "/api/2.0/alerts", alert_body()).get("id"))
    elif len(args) == 2 and args[0] == "update":
        mask = "display_name,query_text,warehouse_id,custom_summary,custom_description,evaluation,schedule"
        print(api("patch", f"/api/2.0/alerts/{args[1]}?update_mask={mask}", alert_body()).get("id"))
    else:
        print(__doc__)
