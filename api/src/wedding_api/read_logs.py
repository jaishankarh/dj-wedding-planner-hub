"""Read one Environment's CloudWatch logs for the Read logs workflow (ticket #159).

Workflow tooling only, never imported by the app. The Read logs workflow signs in to
AWS through GitHub OIDC with that Environment's read-only logs role
(infra/bootstrap/logs.tf) and runs:

    wedding-read-logs query --environment staging --preset errors [--minutes 60]
        [--request-id ID] [--text TEXT] [--job NAME] [--out logs.txt]
    wedding-read-logs role-arn --environment staging --account-from <any role ARN in the account>

`query` finds the Environment's Lambda log groups (/aws/lambda/wedding-<env>-*), runs
one Logs Insights query for the preset and window, and prints at most 500 lines,
newest first. Logs are scrubbed at the source (ADR-021); as a second line of defence
anything that still looks like an email address or phone number is redacted here.
Developer page: docs/developer/features/logs.md.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

REGION = "ap-south-1"
ENVIRONMENTS = ("staging", "production")
PRESETS = ("errors", "request", "function-start", "job")
DEFAULT_MINUTES = 60
MAX_MINUTES = 7 * 24 * 60
LIMIT = 500
MAX_TEXT = 200
POLL_SECONDS = 1.0
MAX_POLLS = 120
LOGS_ROLE = "wedding-github-logs-{environment}"
# Lambda's own lines (INIT_START, START, END, REPORT) and what our code prints.
PRESET_FILTERS = {
    "errors": r"@message like /(?i)(error|exception|traceback|timed out|runtime\.\w+|critical|fatal)/",
    "function-start": (
        r"@message like /(INIT_START|INIT_REPORT|INIT_RUNTIME|Runtime\.\w+|Extension|Lambda Web Adapter"
        r"|Uvicorn running|Application startup|Traceback|Task timed out)/"
    ),
}
REQUEST_ID = re.compile(r"[A-Za-z0-9-]{6,64}")
JOB_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
BOOTSTRAP_HELP = (
    "The logs role is missing or refused this run. Re-apply the bootstrap from AWS CloudShell "
    "(docs/RUNBOOK.md, 'Read the logs'), and run Read logs from main."
)

# A second line of defence only: the logging module scrubs at the source (ADR-021).
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
PHONE = re.compile(
    r"(?<![\w.:/-])(?:\+\d{1,3}[ -]?)?(?:[6-9]\d{9}|[6-9]\d{4}[ -]\d{5}|\d{3}[ -]\d{3}[ -]\d{4})(?![\w.:/-])"
    r"|(?<![\w.:/-])\+\d{1,3}[ -]?\d(?:[ -]?\d){7,13}(?![\w.:/-])"
)


class ReadLogsError(Exception):
    """A clear, one-line reason the logs could not be read."""


@dataclass(frozen=True)
class Request:
    environment: str
    preset: str = "errors"
    minutes: int = DEFAULT_MINUTES
    request_id: str = ""
    text: str = ""
    job: str = ""

    def check(self) -> None:
        if self.environment not in ENVIRONMENTS:
            raise ReadLogsError(f"environment must be one of {', '.join(ENVIRONMENTS)}")
        if self.preset not in PRESETS:
            raise ReadLogsError(f"preset must be one of {', '.join(PRESETS)}")
        if not 1 <= self.minutes <= MAX_MINUTES:
            raise ReadLogsError(f"minutes must be from 1 to {MAX_MINUTES} (7 days)")
        if self.request_id and not REQUEST_ID.fullmatch(self.request_id):
            raise ReadLogsError("request id: letters, digits and dashes only (6 to 64)")
        if self.preset == "request" and not self.request_id:
            raise ReadLogsError("the request preset needs a request id")
        if self.job and not JOB_NAME.fullmatch(self.job):
            raise ReadLogsError("job: a scheduled job's name (lowercase letters, digits, - and _)")
        if self.preset == "job" and not self.job:
            raise ReadLogsError("the job preset needs a job name")
        if len(self.text) > MAX_TEXT or any(not c.isprintable() for c in self.text):
            raise ReadLogsError(f"text filter: one printable line of at most {MAX_TEXT} characters")


def _string(value: str) -> str:
    """A Logs Insights string literal: the filter text can never end the string early."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def build_query(request: Request) -> str:
    filters = []
    if request.preset in PRESET_FILTERS:
        filters.append(PRESET_FILTERS[request.preset])
    if request.request_id:
        literal = _string(request.request_id)
        filters.append(f"(@requestId = {literal} or @message like {literal})")
    if request.preset == "job":
        filters.append(f"@message like {_string(request.job)}")
    if request.text:
        filters.append(f"@message like {_string(request.text)}")
    lines = ["fields @timestamp, @log, @requestId, @message"]
    lines += [f"| filter {f}" for f in filters]
    # One more than shown, so the output can say it was capped.
    lines += ["| sort @timestamp desc", f"| limit {LIMIT + 1}"]
    return "\n".join(lines)


def redact(text: str) -> str:
    return PHONE.sub("[phone]", EMAIL.sub("[email]", text))


def _short_group(log: str, environment: str) -> str:
    name = log.split(":", 1)[-1]
    return name.removeprefix(f"/aws/lambda/wedding-{environment}-")


def render(rows: list[list[dict]], environment: str) -> tuple[list[str], bool]:
    """Lines for the run log, newest first, capped at LIMIT events."""
    capped = len(rows) > LIMIT
    lines = []
    for fields in rows[:LIMIT]:
        values = {f["field"]: f.get("value", "") for f in fields}
        head = [values.get("@timestamp", ""), _short_group(values.get("@log", ""), environment)]
        if values.get("@requestId"):
            head.append(values["@requestId"])
        message = redact(values.get("@message", "").rstrip("\n"))
        first, *rest = message.split("\n")
        lines.append(" ".join([*head, first]))
        lines += ["    " + line for line in rest]
    return lines, capped


def log_groups(client, environment: str) -> list[str]:
    prefix = f"/aws/lambda/wedding-{environment}-"
    names, token = [], None
    while True:
        page = client.describe_log_groups(logGroupNamePrefix=prefix, **({"nextToken": token} if token else {}))
        names += [g["logGroupName"] for g in page.get("logGroups", [])]
        token = page.get("nextToken")
        if not token:
            return names


def _denied(error: Exception) -> bool:
    code = getattr(error, "response", {}).get("Error", {}).get("Code", "")
    return code in {"AccessDeniedException", "AccessDenied", "UnrecognizedClientException", "ExpiredTokenException"}


def read(request: Request, client, now: datetime, sleep=time.sleep) -> tuple[list[str], dict]:
    request.check()
    try:
        groups = log_groups(client, request.environment)
        if not groups:
            raise ReadLogsError(
                f"no log groups under /aws/lambda/wedding-{request.environment}-: has this Environment been deployed?"
            )
        end = now.astimezone(UTC)
        start = end - timedelta(minutes=request.minutes)
        query_id = client.start_query(
            logGroupNames=groups,
            startTime=int(start.timestamp()),
            endTime=int(end.timestamp()),
            queryString=build_query(request),
            limit=LIMIT + 1,
        )["queryId"]
        for _ in range(MAX_POLLS):
            result = client.get_query_results(queryId=query_id)
            status = result.get("status")
            if status == "Complete":
                break
            if status in {"Failed", "Cancelled", "Timeout", "Unknown"}:
                raise ReadLogsError(f"the Logs Insights query ended {status}")
            sleep(POLL_SECONDS)
        else:
            client.stop_query(queryId=query_id)
            raise ReadLogsError("the Logs Insights query took too long: narrow the window or add a filter")
    except ReadLogsError:
        raise
    except Exception as error:
        if _denied(error):
            raise ReadLogsError(f"AWS refused the read ({type(error).__name__}). {BOOTSTRAP_HELP}") from error
        raise
    lines, capped = render(result.get("results", []), request.environment)
    window = {"from": start.strftime("%Y-%m-%dT%H:%M:%SZ"), "to": end.strftime("%Y-%m-%dT%H:%M:%SZ")}
    return lines, {"groups": groups, "capped": capped, **window}


def role_arn(environment: str, account_from: str) -> str:
    """The logs role's ARN in the account another role's ARN names (no new variable to set)."""
    if environment not in ENVIRONMENTS:
        raise ReadLogsError(f"environment must be one of {', '.join(ENVIRONMENTS)}")
    match = re.fullmatch(r"arn:aws:iam::(\d{12}):role/[\w+=,.@/-]+", account_from.strip())
    if not match:
        raise ReadLogsError(
            "no AWS account to read from: the repository variable AWS_ROLE_DEPLOY_STAGING must hold a role ARN "
            "(docs/RUNBOOK.md, 'Read the logs')"
        )
    return f"arn:aws:iam::{match.group(1)}:role/{LOGS_ROLE.format(environment=environment)}"


def _boto3_client():
    from wedding_api.deploy_aws import logs_client  # the one AWS adapter for workflow tooling

    return logs_client(REGION)


def main(argv=None, *, client=None, now=None, stdout=None, stderr=None, sleep=time.sleep) -> int:
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    parser = argparse.ArgumentParser(prog="wedding-read-logs", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    query = commands.add_parser("query", help="read one Environment's logs")
    query.add_argument("--environment", required=True)
    query.add_argument("--preset", default="errors")
    query.add_argument("--minutes", type=int, default=DEFAULT_MINUTES)
    query.add_argument("--request-id", default="")
    query.add_argument("--text", default="")
    query.add_argument("--job", default="")
    query.add_argument("--out", help="also write the lines to this file (the run's artifact)")
    role = commands.add_parser("role-arn", help="the Environment's logs role ARN")
    role.add_argument("--environment", required=True)
    role.add_argument("--account-from", required=True)
    args = parser.parse_args(argv)

    try:
        if args.command == "role-arn":
            print(role_arn(args.environment, args.account_from), file=stdout)
            return 0
        request = Request(args.environment, args.preset, args.minutes, args.request_id.strip(), args.text, args.job.strip())
        request.check()
        lines, facts = read(request, client or _boto3_client(), now or datetime.now(UTC), sleep)
    except ReadLogsError as error:
        print(f"Read logs: {error}", file=stderr)
        return 1
    header = (
        f"Read logs: {request.environment}, preset {request.preset}, {facts['from']} to {facts['to']}, "
        f"{sum(1 for line in lines if not line.startswith('    '))} events, newest first"
    )
    footer = (
        [f"Capped at {LIMIT} events: narrow the window or add a request id or text filter."] if facts["capped"] else []
    )
    text = "\n".join([header, *lines, *footer]) + "\n"
    stdout.write(text)
    if args.out:
        with open(args.out, "w") as handle:
            handle.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
