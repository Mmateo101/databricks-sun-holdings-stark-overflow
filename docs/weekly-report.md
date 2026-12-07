# Weekly report: email and Slack

Every week the review list is delivered without anyone running anything:

| When (America/Monterrey) | What | How |
|---|---|---|
| Wednesday 22:00 | The weekly Job builds the new review list (~1 hour) | Job schedule in `resources/jobs/weekly_fraud_model.yml` |
| Thursday 9:00 | **Formatted email** with the week's numbers | SQL alert *Stack Overflow · Weekly review email* |
| Thursday 9:00 | Snapshot of the *Weekly Review List* dashboard | Dashboard schedule subscription |
| Any failure | Email to the user who deployed the Job | `email_notifications.on_failure` |

## The formatted email

Code in `src/reports/`:

| File | What it is |
|---|---|
| `weekly_email.sql` | One query that returns every row the email needs. Each row has one section flag (`is_summary`, `is_p1`, `is_more`, `is_store`, `is_walkout`) |
| `weekly_email.html` | The email layout: inline-styled HTML for email clients, filled by the alert's Mustache loop `{{#QUERY_RESULT_ROWS}}` |
| `weekly_email_alert.py` | Builds the alert from the two files: `preview`, `create`, `update` |

What the email shows:
1. Header with the week (Thursday to Wednesday).
2. Three tiles: High, Medium and Watch, with the change in High vs. the previous week, and how many employees are on the list out of all evaluated.
3. **Review first:** the top 10 high priority employees with restaurant, discounted checks vs. the store's usual share, trend and the reasons in plain words, plus how many more are in the dashboard.
4. The 5 restaurants with the most employees on the list.
5. Walkouts (unpaid checks) per 1,000 checks above the chain's 90th percentile, for restaurants with 200+ checks that week.
6. Buttons to the dashboard and to the Genie space, and the reminder that a priority means review first, not proof of fraud.

Subject: *Applebee's weekly review list: high priority employees to review this week*. Databricks adds its own header above the template ("… was TRIGGERED" and a link to the alert run); that part cannot be changed. Colors use `bgcolor` attributes as well as CSS because Outlook drops some CSS backgrounds.

Why an alert: Databricks sends the email itself, so no SMTP account or password is stored. The alert evaluates
`p1_employees >= 0`, which is always true, and `retrigger_seconds` makes it send on every weekly evaluation.

### Set up or change it

```bash
export DATABRICKS_CONFIG_PROFILE=<your CLI profile> DATABRICKS_WAREHOUSE_ID=<SQL warehouse id>
export DATABRICKS_HOST_URL=https://<workspace host> REVIEW_DASHBOARD_ID=<dashboard id> REVIEW_GENIE_SPACE_ID=<Genie space id>
export WEEKLY_EMAIL_TO=<comma-separated workspace user emails>
python src/reports/weekly_email_alert.py preview weekly_email_preview.html   # runs the query and renders the email locally
python src/reports/weekly_email_alert.py create                               # first time, prints the alert id
python src/reports/weekly_email_alert.py update <alert id>                    # after editing the SQL or the HTML
```

The preview contains real names: keep it out of the repo. Recipients must be users of the workspace.

To test a send, change the alert's schedule to every 2 minutes, wait until its state is `TRIGGERED`, and set it back
to Thursday 9:00 (or run `update`, which restores the schedule).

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
   Slack does not render the HTML: the message shows the subject (high priority count) and a link to the alert.
4. Send the dashboard snapshot there too:
   ```bash
   databricks api post /api/2.0/lakeview/dashboards/<dashboard id>/schedules/<schedule id>/subscriptions \
     --json '{"subscriber": {"destination_subscriber": {"destination_id": "<destination id>"}}}'
   ```

The full formatted report stays in the email; Slack gets the headline and links.
