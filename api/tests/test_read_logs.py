"""Read logs (ticket #159; ADR-021 amendment): the tool the Read logs workflow runs.

`wedding-read-logs query` signs in with nothing itself: the workflow's OIDC role does.
It finds the Environment's Lambda log groups, runs one CloudWatch Logs Insights query
for the chosen preset and window, and prints at most 500 lines, newest first, with
anything that still looks like an email address or phone number redacted (a second
line of defence; the logging module scrubs at the source). Tests drive it through
`main()` with a fake logs client shaped like boto3's.
"""

from __future__ import annotations

import io
from datetime import UTC, datetime

import pytest

from wedding_api import read_logs

NOW = datetime(2026, 12, 20, 10, 0, 0, tzinfo=UTC)
GROUPS = {
    "staging": ["/aws/lambda/wedding-staging-api", "/aws/lambda/wedding-staging-ops"],
    "production": ["/aws/lambda/wedding-production-api", "/aws/lambda/wedding-production-ops"],
}


class AccessDenied(Exception):
    def __init__(self):
        super().__init__("An error occurred (AccessDeniedException) when calling the StartQuery operation")
        self.response = {"Error": {"Code": "AccessDeniedException"}}


def row(timestamp: str, group: str, message: str, request_id: str = "") -> list[dict]:
    fields = [
        {"field": "@timestamp", "value": timestamp},
        {"field": "@log", "value": f"111122223333:{group}"},
        {"field": "@message", "value": message},
        {"field": "@ptr", "value": "abc"},
    ]
    if request_id:
        fields.append({"field": "@requestId", "value": request_id})
    return fields


class FakeLogs:
    """The four boto3 CloudWatch Logs calls the tool makes, answering from fixed rows."""

    def __init__(self, rows=(), groups=None, status_after=("Running", "Complete"), deny=False):
        self.rows = list(rows)
        self.groups = GROUPS if groups is None else groups
        self.statuses = list(status_after)
        self.deny = deny
        self.queries: list[dict] = []
        self.stopped: list[str] = []

    def describe_log_groups(self, logGroupNamePrefix, **_):
        names = [g for env in self.groups.values() for g in env if g.startswith(logGroupNamePrefix)]
        return {"logGroups": [{"logGroupName": n} for n in names]}

    def start_query(self, **kwargs):
        if self.deny:
            raise AccessDenied()
        self.queries.append(kwargs)
        return {"queryId": "q-1"}

    def get_query_results(self, queryId):
        status = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
        return {"status": status, "results": self.rows if status == "Complete" else []}

    def stop_query(self, queryId):
        self.stopped.append(queryId)
        return {"success": True}


def run(argv: list[str], logs: FakeLogs) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = read_logs.main(["query", *argv], client=logs, now=NOW, stdout=out, stderr=err, sleep=lambda _: None)
    return code, out.getvalue(), err.getvalue()


def test_errors_in_the_last_hour_of_staging_newest_first():
    logs = FakeLogs(rows=[
        row("2026-12-20 09:59:00.000", GROUPS["staging"][0], "ERROR boom\n", "req-2"),
        row("2026-12-20 09:30:00.000", GROUPS["staging"][1], "Traceback (most recent call last):\n  x"),
    ])

    code, out, _ = run(["--environment", "staging", "--preset", "errors"], logs)

    assert code == 0
    (query,) = logs.queries
    assert query["logGroupNames"] == GROUPS["staging"]
    assert query["endTime"] - query["startTime"] == 60 * 60
    assert query["endTime"] == int(NOW.timestamp())
    assert "sort @timestamp desc" in query["queryString"]
    lines = out.splitlines()
    assert lines[1] == "2026-12-20 09:59:00.000 api req-2 ERROR boom"
    assert lines[2].startswith("2026-12-20 09:30:00.000 ops Traceback")
    assert lines[3] == "      x", "a multi-line event keeps its continuation lines, indented under it"


def test_the_output_is_capped_at_500_events_and_says_so(tmp_path):
    logs = FakeLogs(rows=[row(f"2026-12-20 09:{i // 60:02d}:{i % 60:02d}.000", GROUPS["staging"][0], f"ERROR {i}")
                          for i in range(501)])
    out_file = tmp_path / "logs.txt"

    code, out, _ = run(["--environment", "staging", "--out", str(out_file)], logs)

    assert code == 0
    assert "limit 501" in logs.queries[0]["queryString"]
    lines = out.splitlines()
    assert len([line for line in lines if line.startswith("2026-")]) == 500
    assert "ERROR 499" in out and "ERROR 500" not in out
    assert lines[-1].startswith("Capped at 500 events")
    assert out_file.read_text() == out, "the artifact holds exactly what the run log shows"


def test_anything_that_still_looks_like_an_email_or_phone_is_redacted():
    messages = [
        "sign-in code sent to lakshmi.testrao@example.com",
        "call +91 98765 43210 now",
        "call 9876543210 now",
        "call +91-9876543210 now",
        "intl +44 20 7946 0958 here",
    ]
    logs = FakeLogs(rows=[row("2026-12-20 09:00:00.000", GROUPS["staging"][0], m) for m in messages])

    _, out, _ = run(["--environment", "staging"], logs)

    assert "example.com" not in out and "[email]" in out
    for digits in ("98765", "9876543210", "7946"):
        assert digits not in out, digits
    assert out.count("[phone]") == 4


def test_redaction_leaves_timestamps_request_ids_and_lambda_reports_alone():
    kept = [
        "REPORT RequestId: 8f9e2c1a-1234-4bcd-9876-543210abcdef Duration: 1234.56 ms Billed Duration: 1235 ms",
        "at 2026-12-20 10:00:00 epoch 1766224800 account 111122223333",
        "GET /api/health 200 schema 0005 release 0123456789abcdef0123456789abcdef01234567",
    ]
    logs = FakeLogs(rows=[row("2026-12-20 09:00:00.000", GROUPS["staging"][0], m) for m in kept])

    _, out, _ = run(["--environment", "staging"], logs)

    for message in kept:
        assert message in out


def test_production_reads_production_groups_only():
    logs = FakeLogs()

    code, _, _ = run(["--environment", "production", "--preset", "function-start", "--minutes", "15"], logs)

    assert code == 0
    query = logs.queries[0]
    assert query["logGroupNames"] == GROUPS["production"]
    assert query["endTime"] - query["startTime"] == 15 * 60
    assert "INIT_START" in query["queryString"]


@pytest.mark.parametrize("argv, reason", [
    (["--environment", "dev"], "environment must be one of staging, production"),
    (["--environment", "staging", "--minutes", "10081"], "7 days"),
    (["--environment", "staging", "--minutes", "0"], "minutes"),
    (["--environment", "staging", "--preset", "everything"], "preset must be one of"),
    (["--environment", "staging", "--preset", "request"], "needs a request id"),
    (["--environment", "staging", "--preset", "job"], "needs a job name"),
    (["--environment", "staging", "--request-id", 'x" or 1=1'], "request id"),
    (["--environment", "staging", "--text", "two\nlines"], "text filter"),
])
def test_bad_inputs_stop_before_any_aws_call_with_a_reason(argv, reason):
    logs = FakeLogs()

    code, out, err = run(argv, logs)

    assert code == 1 and out == ""
    assert reason in err
    assert logs.queries == []


def test_a_week_is_the_longest_window():
    logs = FakeLogs()

    code, _, _ = run(["--environment", "staging", "--minutes", str(7 * 24 * 60)], logs)

    assert code == 0
    assert logs.queries[0]["endTime"] - logs.queries[0]["startTime"] == 7 * 24 * 60 * 60


def test_the_request_preset_finds_one_request_by_id():
    logs = FakeLogs()

    run(["--environment", "staging", "--preset", "request", "--request-id", "8f9e2c1a-1234"], logs)

    assert '@requestId = "8f9e2c1a-1234"' in logs.queries[0]["queryString"]


def test_the_job_preset_names_the_scheduled_job():
    logs = FakeLogs()

    run(["--environment", "staging", "--preset", "job", "--job", "db-backup"], logs)

    query = logs.queries[0]["queryString"]
    assert '@message like "db-backup"' in query
    assert "INIT_START" not in query and "traceback" not in query


def test_a_text_filter_cannot_break_out_of_its_string():
    logs = FakeLogs()

    run(["--environment", "staging", "--text", 'a" | fields @message | filter "b\\'], logs)

    query = logs.queries[0]["queryString"]
    assert '@message like "a\\" | fields @message | filter \\"b\\\\"' in query
    filters = [line for line in query.splitlines() if line.startswith("| filter")]
    assert len(filters) == 2, "the preset's filter and the text filter, nothing injected"


def test_before_the_bootstrap_is_reapplied_aws_refusal_says_what_to_do():
    code, out, err = run(["--environment", "production"], FakeLogs(deny=True))

    assert code == 1 and out == ""
    assert "Re-apply the bootstrap from AWS CloudShell" in err


def test_an_environment_never_deployed_says_so():
    code, _, err = run(["--environment", "staging"], FakeLogs(groups={}))

    assert code == 1
    assert "no log groups under /aws/lambda/wedding-staging-" in err


def test_a_query_that_never_finishes_is_stopped():
    logs = FakeLogs(status_after=("Running",))

    code, _, err = run(["--environment", "staging"], logs)

    assert code == 1 and "took too long" in err
    assert logs.stopped == ["q-1"]


def test_a_failed_query_is_reported():
    code, _, err = run(["--environment", "staging"], FakeLogs(status_after=("Failed",)))

    assert code == 1 and "ended Failed" in err


def test_the_logs_role_arn_comes_from_the_account_of_an_existing_role():
    out = io.StringIO()

    code = read_logs.main(["role-arn", "--environment", "production",
                           "--account-from", "arn:aws:iam::111122223333:role/wedding-github-deploy-staging"], stdout=out)

    assert code == 0
    assert out.getvalue().strip() == "arn:aws:iam::111122223333:role/wedding-github-logs-production"


def test_without_a_role_variable_the_role_arn_step_explains():
    err = io.StringIO()

    code = read_logs.main(["role-arn", "--environment", "staging", "--account-from", ""], stderr=err)

    assert code == 1
    assert "AWS_ROLE_DEPLOY_STAGING" in err.getvalue()


def test_the_calls_match_the_real_cloudwatch_logs_api():
    """botocore's Stubber validates each call's parameters against the service model."""
    import boto3
    from botocore.stub import ANY, Stubber

    client = boto3.client("logs", region_name="ap-south-1", aws_access_key_id="x", aws_secret_access_key="x")
    stub = Stubber(client)
    stub.add_response("describe_log_groups", {"logGroups": [{"logGroupName": GROUPS["staging"][0]}]},
                      {"logGroupNamePrefix": "/aws/lambda/wedding-staging-"})
    stub.add_response("start_query", {"queryId": "q-1"},
                      {"logGroupNames": [GROUPS["staging"][0]], "startTime": ANY, "endTime": ANY,
                       "queryString": ANY, "limit": 501})
    stub.add_response("get_query_results", {"status": "Complete", "results": [
        [{"field": "@timestamp", "value": "2026-12-20 09:59:00.000"}, {"field": "@message", "value": "ERROR x"}]]},
        {"queryId": "q-1"})

    with stub:
        out = io.StringIO()
        code = read_logs.main(["query", "--environment", "staging"], client=client, now=NOW, stdout=out,
                              sleep=lambda _: None)

    assert code == 0 and "ERROR x" in out.getvalue()
    stub.assert_no_pending_responses()
