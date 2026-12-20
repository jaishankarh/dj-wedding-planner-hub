# ADR-021: Central Logging and Error Alerts in CloudWatch, Mumbai

- **Status:** Decided (2026-12-17; amended 2026-12-20: client error reports carry their message after the pattern scrub, see below)
- **Context:** A failing RSVP page on a Bulk send evening must be noticed in minutes, because relatives give up rather than report it. The app runs as several pieces (the API, the backup job, scheduled jobs, the inbound email handler, the web app and the Coordinator app), so their logs must be readable in one place. Error reports can carry names and phone numbers, and ADR-012 keeps logs in India or scrubbed. Hosted error trackers such as Sentry store data only in the US or the EU (Frankfurt).
- **Decision:**
  - **One central log service: Amazon CloudWatch Logs in Mumbai.** Every component pushes its logs there:
    - Lambdas (API, backups, scheduled jobs, inbound email) log directly;
    - the web app and the Coordinator app send their errors (and the Coordinator app its sync failures) to the API's `/client-errors` endpoint, which logs them.
  - **One logging module, used by every component:** structured JSON lines carrying the environment, component, release and a **request ID** passed from browser to API to job, so one failure can be followed across components with CloudWatch Logs Insights.
  - **Scrubbed at the source.** The logging module masks names, phone numbers, email addresses, postal addresses, ID numbers and free text before a line is written. Tests assert that a known seed Guest's details never appear in any log line.
  - **Alerts:** CloudWatch alarms on API errors above a small threshold in 5 minutes, Lambda throttles, and failed SES sends, emailed with the backup alerts through one SNS topic to the builder and every Tech Deputy (ADR-017).
  - **Retention:** 30 days, then logs expire. Archived and Closed Wind-down Stages (ADR-016) delete them with everything else.
  - **Swappable:** error reporting stays behind its provider-neutral interface (ADR-012), so a hosted tracker could be added later, scrubbed, without touching domain code.
- **Considered Options:**
  - *Sentry:* better grouping and screenshots, but data leaves India (US or Frankfurt only).
  - *A self-hosted log stack (e.g. Grafana Loki or OpenSearch):* India-hosted, but an always-on server someone must run, including on the wedding days.
- **Consequences:** Error grouping is cruder than a dedicated tracker; Logs Insights saved queries ("errors by page in the last hour") make up for some of it, and are listed in the runbook.

## Amendment (2026-12-20): client error reports carry full details

Decided by the builder in the Spec 0.2 assumptions review (ticket #149). A report that holds only an error's type and code locations is too thin to fix a frontend bug, so browser error reports to `/client-errors` now carry:

- the **error message**, run through the logging module's pattern net (emails, phone numbers and long digit runs, token-shaped strings) and then cut to 1,000 characters;
- the **route path** without its query string or `#` fragment (Magic Link tokens and search text live there);
- **browser and OS**, and the **full stack**, own and third-party frames (each frame's address also without query or fragment);
- the Release and the last request ID, as before.

Still never accepted: form values, page text, the query string and the fragment; unknown fields are dropped.

**Why this departs from "free text is masked":** the scrubber can recognise emails, phones and tokens by their shape but **not names**, so a message such as `Cannot read 'name' of Priya` can put a name in a log line. The builder accepts that for this one source, because the logs stay in Mumbai for 30 days, are read only by the builder and the Tech Deputies, and a frontend bug that can't be diagnosed costs more on a Bulk send evening. The exception lives in its own field kinds (`reported_message`, `reported_path`, `reported_label`) used only by client error reports; every other line keeps the original rule, and the suite-wide test that no seed person's details appear in any log line still runs (its client error tests plant only details the net can catch in the free-text fields).

**Considered:** keeping messages out (the original rule; too little to fix bugs from); scrubbing names against the guest list before logging (would mean the logging path reads personal data, and misses nicknames and misspellings).

**Amendment, 2026-12-20 (ticket #159): agents read scrubbed logs through the Read logs workflow.** Cloud agents and the builder (from a phone) may read CloudWatch logs through the **Read logs** GitHub Actions workflow (`.github/workflows/read-logs.yml`), which prints at most 500 matching lines in its run log and as a downloadable artifact. This is allowed because logs are scrubbed at the source (above), so what reaches the run log holds no names, phones, emails, addresses or free text; the workflow also redacts anything that still looks like an email address or phone number, as a second line of defence. The repository is private. Each Environment has its own read-only role (`wedding-github-logs-staging`, `wedding-github-logs-production`), trusted only from that workflow on `main`, limited to CloudWatch Logs reads of that Environment's log groups in Mumbai; the production role can't be used from any other workflow or branch. Cloud sessions still hold no AWS credentials (ADR-020): an agent starts the workflow through the GitHub API and reads the run.
