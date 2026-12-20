"""The `forced-deploy` issue (Spec 0.1, #108; ADR-020).

A Forced Deploy that goes opens one issue, 'Fix checks bypassed on <date>', listing the
failed checks and the run link and assigned to the Tech Deputies. The first time every
required check passes on main, it is closed with a comment linking that run. The rules
live here; the workflows only call the command. GitHub is a fake behind the same seam.
"""

import json

import pytest

from wedding_api import deploy_forced
from wedding_api.deploy_plan import REQUIRED_CHECKS

REPO = "https://github.com/owner/wedding"
RUN = f"{REPO}/actions/runs/42"
CI_RUN = f"{REPO}/actions/runs/77"
ALL_PASS = {name: "pass" for name in REQUIRED_CHECKS}


class FakeGitHub:
    """Issues and labels in memory; every request recorded as (method, path)."""

    def __init__(self, issues=None, labels=("bug",)):
        self.issues = {i["number"]: dict(i) for i in (issues or [])}
        self.labels = set(labels)
        self.comments = []
        self.calls = []

    def request(self, method, path, body=None):
        self.calls.append((method, path))
        if method == "GET" and path.startswith("labels/"):
            return (200, {"name": path[7:]}) if path[7:] in self.labels else (404, None)
        if method == "POST" and path == "labels":
            self.labels.add(body["name"])
            return 201, body
        if method == "POST" and path == "issues":
            number = max(self.issues, default=0) + 1
            self.issues[number] = {"number": number, "state": "open", **body}
            return 201, {"number": number, "html_url": f"{REPO}/issues/{number}"}
        if method == "GET" and path.startswith("issues?"):
            label = path.split("labels=")[1].split("&")[0]
            found = [i for i in self.issues.values() if i["state"] == "open" and label in i.get("labels", [])]
            return 200, found
        if method == "POST" and path.endswith("/assignees"):
            self.issues[int(path.split("/")[1])]["assignees"] = body["assignees"]
            return 201, {}
        if method == "POST" and path.endswith("/comments"):
            self.comments.append((int(path.split("/")[1]), body["body"]))
            return 201, {}
        if method == "PATCH" and path.startswith("issues/"):
            self.issues[int(path.split("/")[1])].update(body)
            return 200, {}
        raise AssertionError(f"unexpected {method} {path}")


def forced_plan(**changes):
    plan = {
        "decision": "go",
        "forced": True,
        "failed_checks": ["api-tests", "e2e-tests"],
        "notifications": ["deploy-log-comment", "mention-tech-deputies", "open-forced-deploy-issue"],
        "request": {"kind": "production", "commit": "abc1234def", "force": True, "requested_by": "Jaishankar in chat via Claude"},
    }
    plan.update(changes)
    return plan


def issue_for(plan, deputies="deputy-one, @deputy-two"):
    return deploy_forced.forced_issue(plan, today="2027-01-10", run_url=RUN, repo_url=REPO, tech_deputies=deputies)


# --- which issue ---------------------------------------------------------------------


def test_a_forced_deploy_gets_an_issue_naming_the_date_the_checks_and_the_run():
    issue = issue_for(forced_plan())

    assert issue["title"] == "Fix checks bypassed on 2027-01-10"
    assert issue["labels"] == ["forced-deploy"]
    assert issue["assignees"] == ["deputy-one", "deputy-two"]
    for text in ("`api-tests`", "`e2e-tests`", RUN, "abc1234", "Jaishankar in chat via Claude"):
        assert text in issue["body"]


@pytest.mark.parametrize(
    "plan",
    [
        forced_plan(forced=False, failed_checks=[], notifications=["deploy-log-comment", "mention-tech-deputies"]),
        forced_plan(decision="stop", forced=False, notifications=["deploy-log-comment", "mention-tech-deputies"]),
        None,
    ],
    ids=["force with every check passing", "stopped by the freeze", "no plan"],
)
def test_only_a_forced_deploy_that_goes_gets_an_issue(plan):
    assert issue_for(plan) is None


def test_no_tech_deputies_set_leaves_it_unassigned_and_says_so():
    issue = issue_for(forced_plan(), deputies="")

    assert issue["assignees"] == []
    assert "TECH_DEPUTIES" in issue["body"]


# --- opening -------------------------------------------------------------------------


def test_opening_creates_the_label_once_and_the_issue():
    github = FakeGitHub()

    number, _ = deploy_forced.open_forced_issue(github, issue_for(forced_plan()))

    assert "forced-deploy" in github.labels
    assert github.issues[number]["title"] == "Fix checks bypassed on 2027-01-10"
    assert ("POST", "labels") in github.calls

    github.calls.clear()
    deploy_forced.open_forced_issue(github, issue_for(forced_plan()))
    assert ("POST", "labels") not in github.calls


def test_a_refused_issue_fails_loudly():
    class Refusing(FakeGitHub):
        def request(self, method, path, body=None):
            return (403, {"message": "Resource not accessible"}) if path == "issues" else super().request(method, path, body)

    with pytest.raises(deploy_forced.GitHubError, match="403"):
        deploy_forced.open_forced_issue(Refusing(), issue_for(forced_plan()))


def test_the_issue_is_opened_first_then_assigned_and_mentions_the_deputies():
    github = FakeGitHub()

    number, warning = deploy_forced.open_forced_issue(github, issue_for(forced_plan()))

    assert warning is None
    assert github.calls[-2:] == [("POST", "issues"), ("POST", f"issues/{number}/assignees")]
    assert github.issues[number]["assignees"] == ["deputy-one", "deputy-two"]
    assert "@deputy-one" in github.issues[number]["body"] and "@deputy-two" in github.issues[number]["body"]


def test_an_unassignable_tech_deputy_still_leaves_the_issue_open_and_says_so():
    # #108 review: GitHub answers 422 for a login that can't be assigned; the issue must survive.
    class NoAssignees(FakeGitHub):
        def request(self, method, path, body=None):
            if path == "issues" and body.get("assignees"):
                return 422, {"message": "Validation Failed"}
            if path.endswith("/assignees"):
                return 422, {"message": "Validation Failed"}
            return super().request(method, path, body)

    github = NoAssignees()
    number, warning = deploy_forced.open_forced_issue(github, issue_for(forced_plan(), deputies="deputy-one, not-a-user"))

    assert github.issues[number]["title"] == "Fix checks bypassed on 2027-01-10"
    assert "422" in warning and "not-a-user" in warning
    assert "@not-a-user" in github.issues[number]["body"]


def test_no_tech_deputies_makes_no_assign_call():
    github = FakeGitHub()

    number, warning = deploy_forced.open_forced_issue(github, issue_for(forced_plan(), deputies=""))

    assert warning is None
    assert ("POST", f"issues/{number}/assignees") not in github.calls


def test_waived_checks_are_not_listed_as_bypassed():
    issue = issue_for(forced_plan(failed_checks=["api-tests", "release-compat"], waived_checks=["release-compat"]))

    assert "`api-tests`" in issue["body"]
    assert "`release-compat`" not in issue["body"]


def test_open_command_reports_an_assignment_it_could_not_make_and_still_succeeds(tmp_path, capsys, monkeypatch):
    class NoAssignees(FakeGitHub):
        def request(self, method, path, body=None):
            if path.endswith("/assignees"):
                return 422, {"message": "Validation Failed"}
            return super().request(method, path, body)

    github = NoAssignees()
    monkeypatch.setattr(deploy_forced, "rest_github", lambda: github)
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(forced_plan()))

    code = deploy_forced.main(
        ["open", "--plan", str(plan), "--today", "2027-01-10", "--run-url", RUN, "--repo-url", REPO, "--tech-deputies", "x"]
    )

    out = capsys.readouterr()
    assert code == 0
    assert "opened #1" in out.out
    assert "422" in out.out + out.err
    assert len(github.issues) == 1


# --- closing -------------------------------------------------------------------------


def open_issues():
    return [
        {"number": 5, "state": "open", "labels": ["forced-deploy"]},
        {"number": 6, "state": "open", "labels": ["forced-deploy"]},
        {"number": 7, "state": "open", "labels": ["bug"]},
    ]


def test_the_first_fully_green_run_on_main_closes_every_open_forced_deploy_issue_with_its_link():
    github = FakeGitHub(open_issues())

    closed = deploy_forced.close_forced_issues(github, ALL_PASS, CI_RUN)

    assert closed == [5, 6]
    assert github.issues[5]["state"] == "closed" and github.issues[6]["state"] == "closed"
    assert github.issues[7]["state"] == "open"
    assert [n for n, _ in github.comments] == [5, 6]
    assert all(CI_RUN in text for _, text in github.comments)


@pytest.mark.parametrize("result", ["fail", "missing"])
def test_a_run_with_any_required_check_not_passing_closes_nothing(result):
    github = FakeGitHub(open_issues())

    assert deploy_forced.close_forced_issues(github, {**ALL_PASS, "web-tests": result}, CI_RUN) == []
    assert github.issues[5]["state"] == "open"
    assert github.calls == []


def test_a_required_check_never_reported_closes_nothing():
    checks = {k: v for k, v in ALL_PASS.items() if k != "docs-build"}

    assert deploy_forced.close_forced_issues(FakeGitHub(open_issues()), checks, CI_RUN) == []


# --- the command ---------------------------------------------------------------------


def test_open_command_says_when_there_is_nothing_to_open(tmp_path, capsys, monkeypatch):
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(forced_plan(forced=False, notifications=[])))
    monkeypatch.setattr(deploy_forced, "rest_github", lambda: pytest.fail("no GitHub call without an issue"))

    code = deploy_forced.main(
        ["open", "--plan", str(plan), "--today", "2027-01-10", "--run-url", RUN, "--repo-url", REPO, "--tech-deputies", "x"]
    )

    assert code == 0
    assert "not a Forced Deploy" in capsys.readouterr().out


def test_open_command_opens_through_github(tmp_path, capsys, monkeypatch):
    github = FakeGitHub()
    monkeypatch.setattr(deploy_forced, "rest_github", lambda: github)
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(forced_plan()))

    code = deploy_forced.main(
        ["open", "--plan", str(plan), "--today", "2027-01-10", "--run-url", RUN, "--repo-url", REPO, "--tech-deputies", "x"]
    )

    assert code == 0
    assert "opened" in capsys.readouterr().out
    assert len(github.issues) == 1


def test_close_command_reads_the_check_results(tmp_path, capsys, monkeypatch):
    github = FakeGitHub(open_issues())
    monkeypatch.setattr(deploy_forced, "rest_github", lambda: github)
    checks = tmp_path / "checks.json"
    checks.write_text(json.dumps({"checks": ALL_PASS}))

    assert deploy_forced.main(["close", "--checks", str(checks), "--run-url", CI_RUN]) == 0
    assert "closed #5, #6" in capsys.readouterr().out


def test_the_command_fails_without_a_token(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(forced_plan()))

    code = deploy_forced.main(
        ["open", "--plan", str(plan), "--today", "2027-01-10", "--run-url", RUN, "--repo-url", REPO, "--tech-deputies", "x"]
    )

    assert code == 2
    assert "GH_TOKEN" in capsys.readouterr().err


def test_the_rest_client_sends_the_token_and_reads_errors():
    import http.server
    import threading

    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, self.headers["Authorization"], body))
            self.send_response(422)
            self.end_headers()
            self.wfile.write(json.dumps({"message": "Validation Failed"}).encode())

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        github = deploy_forced.RestGitHub("t0ken", "owner/wedding", f"http://127.0.0.1:{server.server_port}")
        status, data = github.request("POST", "issues", {"title": "x"})
    finally:
        server.shutdown()

    assert (status, data) == (422, {"message": "Validation Failed"})
    assert seen == [("/repos/owner/wedding/issues", "Bearer t0ken", {"title": "x"})]
