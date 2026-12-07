"""Weekly review email as a Databricks SQL alert (no SMTP credentials needed).

The alert runs weekly_email.sql every Thursday after the Wednesday Job and always fires, so the simple email in
weekly_email.html goes out every week. The email has no data: it links to the dashboards and the Genie space.

Environment:
  DATABRICKS_CONFIG_PROFILE   CLI profile
  DATABRICKS_WAREHOUSE_ID     SQL warehouse
  WEEKLY_EMAIL_TO             comma-separated recipient emails (workspace users)
  WEEKLY_EMAIL_SLACK          optional notification destination id (Slack) to also receive the alert
  DATABRICKS_HOST_URL         workspace URL, for the links
  WEEKLY_EMAIL_DASHBOARDS     dashboards to link, "Title|dashboard id" separated by ";"
  REVIEW_GENIE_SPACE_ID       Genie space to link

python src/reports/weekly_email_alert.py preview out.html  -> writes the email locally
python src/reports/weekly_email_alert.py create            -> creates the alert, prints its id
python src/reports/weekly_email_alert.py update ALERT_ID   -> replaces query, template, schedule and recipients
"""
import html
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CATALOG = os.environ.get("DATABRICKS_CATALOG", "applebees_semantic")
NAME = "Stack Overflow · Weekly review email"
SUBJECT = "Applebee's weekly review list is ready"
SCHEDULE = {"quartz_cron_schedule": "0 0 9 ? * THU", "timezone_id": "America/Monterrey"}


def query():
    sql = (HERE / "weekly_email.sql").read_text(encoding="utf-8")
    sql = "\n".join(l for l in sql.splitlines() if not l.strip().startswith("--"))
    return sql.replace("${catalog}", CATALOG).strip()


def template():
    host = os.environ.get("DATABRICKS_HOST_URL", "").rstrip("/")
    page = (HERE / "weekly_email.html").read_text(encoding="utf-8")
    links = []
    for item in os.environ.get("WEEKLY_EMAIL_DASHBOARDS", "").split(";"):
        if "|" in item:
            title, dashboard = (x.strip() for x in item.split("|", 1))
            links.append(f'&#8594; <a href="{host}/dashboardsv3/{dashboard}/published" '
                         f'style="color:#b5121b;font-weight:bold">{html.escape(title)}</a>')
    if not links:
        raise ValueError("Set WEEKLY_EMAIL_DASHBOARDS, e.g. 'Weekly Review List|<dashboard id>'")
    page = page.replace("__DASHBOARD_LINKS__", "<br>\n".join(links))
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
            "notification": {"notify_on_ok": False, "retrigger_seconds": 60, "subscriptions": subscriptions},
        },
        "schedule": SCHEDULE,
    }


def preview(out):
    Path(out).write_text(f"<!-- Subject: {html.escape(SUBJECT)} -->\n" + template(), encoding="utf-8")
    print(f"wrote {out}; subject: {SUBJECT}")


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
