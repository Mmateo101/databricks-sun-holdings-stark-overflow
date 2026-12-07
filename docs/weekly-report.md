# Weekly report: email and Slack

Every week the review list is delivered without anyone running anything:

| When (America/Monterrey) | What | How |
|---|---|---|
| Wednesday 22:00 | The weekly Job builds the new review list (~1 hour) | Job schedule in `resources/jobs/weekly_fraud_model.yml` |
| Thursday 9:00 | **Email** saying the list is ready, with links to the dashboards and Genie | SQL alert *Stack Overflow · Weekly review email* |
| Thursday 9:00 | Snapshot of the *Weekly Review List* dashboard | Dashboard schedule subscription |
| Any failure | Email to the user who deployed the Job | `email_notifications.on_failure` |

## The weekly email

A short, fixed email (no data in it) that says the list is ready and links to the dashboards and to the Genie space
*Applebee's Weekly Review List*. The numbers live in the dashboards; the email only takes people there.

Code in `src/reports/`:

| File | What it is |
|---|---|
| `weekly_email.html` | The template: title, links to each dashboard (`__DASHBOARD_LINKS__`), a link to Genie for questions, and the reminder that a priority means review first, not proof of fraud |
| `weekly_email.sql` | The query the alert evaluates: high priority employees in the latest week. The condition (>= 0) is always true |
| `weekly_email_alert.py` | Builds the alert from the two files: `preview`, `create`, `update` |

Subject: *Applebee's weekly review list is ready*. Databricks adds its own header above the template ("… was
TRIGGERED", "You're receiving this email…" and "View alert run: <link>"); alerts do not allow removing it. Removing it would need our own mail service (SMTP account and password), which this setup avoids.

Why an alert: Databricks sends the email itself, so no SMTP account or password is stored. `retrigger_seconds` makes
it send on every weekly evaluation, not only when the state changes. A first version filled the email with tables
from the query (`{{#QUERY_RESULT_ROWS}}`), but Outlook showed those sections blank, so the email now only links out.

### Set up or change it

```bash
export DATABRICKS_CONFIG_PROFILE=<your CLI profile> DATABRICKS_WAREHOUSE_ID=<SQL warehouse id>
export DATABRICKS_HOST_URL=https://<workspace host> REVIEW_GENIE_SPACE_ID=<Genie space id>
export WEEKLY_EMAIL_DASHBOARDS="Weekly Review List|<dashboard id>;<Another dashboard>|<dashboard id>"
export WEEKLY_EMAIL_TO=<comma-separated workspace user emails>
python src/reports/weekly_email_alert.py preview weekly_email_preview.html   # writes the email locally
python src/reports/weekly_email_alert.py create                               # first time, prints the alert id
python src/reports/weekly_email_alert.py update <alert id>                    # new dashboards, recipients or text
```

Recipients must be users of the workspace. To test a send, change the alert's schedule to every 2 minutes, wait
until it is evaluated again, and set it back to Thursday 9:00 (`update` also restores it).

## Slack

Databricks can post the same alert and the dashboard snapshot to a Slack channel through a **notification
destination** (an incoming webhook). The webhook URL works like a password for the channel, so the person who creates
it pastes it straight into Databricks; it is never stored in the repo.

1. In Slack: create an app (or use an existing one) → **Incoming Webhooks** → turn on → **Add New Webhook to Workspace**
   → choose the channel → copy the URL.
2. In Databricks (workspace admin): **Settings → Notifications → Notification destinations → Add destination** →
   type **Slack** → name it, paste the URL → **Create**. Copy the destination id.
3. Send the weekly email alert there too:
   ```bash
   export WEEKLY_EMAIL_SLACK=<destination id>
   python src/reports/weekly_email_alert.py update <alert id>
   ```
   Slack shows the subject and a link to the alert run.
4. Send the dashboard snapshot there too:
   ```bash
   databricks api post /api/2.0/lakeview/dashboards/<dashboard id>/schedules/<schedule id>/subscriptions \
     --json '{"subscriber": {"destination_subscriber": {"destination_id": "<destination id>"}}}'
   ```
