# Read logs

**What it does:** lets cloud agents and the builder (from a phone) read one Environment's CloudWatch logs without AWS credentials in the session (ticket #159, Spec 0.2; ADR-021 amendment, ADR-020). The **Read logs** workflow signs in through GitHub OIDC with a read-only logs role, runs one CloudWatch Logs Insights query, and prints at most 500 lines, newest first, in the run log and as the `logs` artifact. Steps for people and agents: RUNBOOK → [Read the logs](../../RUNBOOK.md#read-the-logs).

## How it works

- **Workflow:** `.github/workflows/read-logs.yml`, `workflow_dispatch` only, inputs `environment` (`staging`, `production`), `preset` (`errors`, `request`, `function-start`, `job`), `minutes` (default 60), and optional `request_id`, `text`, `job`. Permissions `contents: read`, `id-token: write`. Inputs reach commands through `env`, never pasted into a script.
- **Role:** the step **Logs role** runs `wedding-read-logs role-arn`, which takes the account id from the repository variable `AWS_ROLE_DEPLOY_STAGING` and names `wedding-github-logs-<environment>` (no new variable). **Show the OIDC subject** prints the subject (#80), then `configure-aws-credentials` signs in. If the sign-in fails, **Explain a refused sign-in** prints an `::error` saying to re-apply the bootstrap from CloudShell. The roles: [infrastructure](infrastructure.md#read-logs-roles-159).
- **Tool:** `wedding-read-logs query` (`api/src/wedding_api/read_logs.py`), workflow tooling, never imported by the app:
  1. checks the inputs (Environment, preset, 1 to 10080 minutes, request id `[A-Za-z0-9-]{6,64}`, job name, a text filter of one printable line up to 200 characters) before any AWS call;
  2. finds the log groups with `DescribeLogGroups` prefix `/aws/lambda/wedding-<env>-` (today `api` and `ops`; future job functions are picked up by name);
  3. builds the Insights query: `fields @timestamp, @log, @requestId, @message`, the preset's filter, then the request id / job / text filters as escaped string literals (they can't end the string or add commands), `sort @timestamp desc`, `limit 501`;
  4. polls `GetQueryResults` (up to 2 minutes, then `StopQuery`);
  5. prints a header line, one line per event (`<timestamp> <function> [<request id>] <message>`, continuation lines indented), and `Capped at 500 events…` when there were more; `--out` writes the same text to the artifact.
- **Redaction (second line of defence):** email addresses become `[email]`; Indian mobile numbers (`98765 43210`, `+91-9876543210`), `+<country code>` numbers and `ddd ddd dddd` numbers become `[phone]`. Timestamps, epoch seconds, account ids, request ids and commit ids are left alone. The logging module (#148) is the real scrubber (ADR-021).
- **Presets:** `errors` matches error, exception, traceback, timed out, `Runtime.*`, critical, fatal (case-insensitive); `function-start` matches `INIT_START`, `INIT_REPORT`, `INIT_RUNTIME`, `Runtime.*`, extension and Web Adapter lines, Uvicorn's startup lines, tracebacks and timeouts; `request` matches `@requestId` or the id in the message; `job` matches the job's name in the message. #148 adds request ids to every line, which sharpens `request`.

## Permissions and access checks

No app endpoint or Permission: who may run it is who may run workflows in the repository (the builder and Tech Deputies). The production role is trusted only from this workflow on `main`. Cloud sessions never hold AWS credentials; agents dispatch the workflow with `gh api` (AGENTS.md).

## Tests

- `api/tests/test_read_logs.py`: through `main()` with a fake boto3-shaped client: newest first and formatting, the 500 cap and its note, the artifact equals the run log, email and phone redaction (and what is left alone), production reads production's groups, every bad input stops before any AWS call, a week is the longest window, each preset's filter, a text filter can't break out of its string, an AWS refusal says to re-apply the bootstrap, a never-deployed Environment, a query that never finishes is stopped, a failed query, the role ARN; and one run against a real boto3 client under botocore's `Stubber`, which checks every call's parameters against the service model.
- `api/tests/test_read_logs_workflow.py`: inputs, one sign-in with the computed logs role in Mumbai, the trusted subject is this file on `main`, the refused-sign-in step, inputs only through `env`, the artifact upload, permissions.
- `infra/bootstrap/tests/test_bootstrap.py`: `LogsTrust`, `LogsPermissions` (see [infrastructure](infrastructure.md#read-logs-roles-159)).

## Known issues

- **No successful run against AWS yet.** The first one (staging, run 50887818620) signed in, then was refused with `AccessDeniedException`: the logs roles allowed `DescribeLogGroups` only on the Environment's own log groups, but AWS checks that list call against an empty log-group ARN. Both roles now allow it on `log-group:*` in Mumbai; it takes effect once the bootstrap is re-applied from CloudShell ([troubleshooting](../troubleshooting.md#read-logs-fails-aws-refused-the-read-accessdeniedexception)). See [infrastructure](infrastructure.md#known-issues-and-gaps) for what the wildcards expose.
- It runs only from `main`, so a change to the workflow can't be tried from a branch.
