"""Security promises of the bootstrap root (ticket #64, ADR-027).

Expected values come from Spec 0.1 (#5): the workflow file names, the
`refs/heads/main` rule for production, the `wedding-staging-*` prefix and the
per-environment state keys. Run with:  python -m unittest discover infra/bootstrap/tests
"""

import pathlib
import re
import unittest

from iam_model import ACCOUNT_ID, Root

ROOT = Root(pathlib.Path(__file__).resolve().parent.parent)

REPO = "jaishankarh/dj-wedding-planner-hub"
MAIN = "refs/heads/main"
STATE_BUCKET = f"wedding-tofu-state-{ACCOUNT_ID}"
STAGING_STATE = f"arn:aws:s3:::{STATE_BUCKET}/staging/terraform.tfstate"
STAGING_LOCK = f"arn:aws:s3:::{STATE_BUCKET}/staging/terraform.tfstate.tflock"
PRODUCTION_STATE = f"arn:aws:s3:::{STATE_BUCKET}/production/terraform.tfstate"
PRODUCTION_LOCK = f"arn:aws:s3:::{STATE_BUCKET}/production/terraform.tfstate.tflock"
STATE_KEY = "<aws_kms_key.state.arn>"

PLAN = "wedding-github-plan"
STAGING = "wedding-github-deploy-staging"
PRODUCTION = "wedding-github-deploy-production"
LOGS_STAGING = "wedding-github-logs-staging"
LOGS_PRODUCTION = "wedding-github-logs-production"
STAGING_BOUNDARY = f"arn:aws:iam::{ACCOUNT_ID}:policy/wedding-boundary-staging"
PRODUCTION_BOUNDARY = f"arn:aws:iam::{ACCOUNT_ID}:policy/wedding-boundary-production"


# GitHub's subject names the owner and repository with their immutable ids in the `repo`
# claim (seen in the #80 diagnosis), but by name in `job_workflow_ref`.
REPO_CLAIM = "jaishankarh@7228666/dj-wedding-planner-hub@1495441903"


def sub(workflow: str, ref: str, repo: str = REPO, repo_claim: str = REPO_CLAIM) -> str:
    """The subject claim GitHub sends once the repo's template is repo, ref, job_workflow_ref."""
    return f"repo:{repo_claim}:ref:{ref}:job_workflow_ref:{repo}/.github/workflows/{workflow}@{ref}"


def arn(service: str, resource: str, region: str = "ap-south-1") -> str:
    return f"arn:aws:{service}:{region}:{ACCOUNT_ID}:{resource}"


def tagged(env: str) -> dict:
    return {"aws:ResourceTag/wedding-env": env}


# The wedding domain's hosted zone, made by the bootstrap (#225). The model leaves the id
# as a reference, which is exactly what the policies must name.
WEDDING_ZONE = "arn:aws:route53:::hostedzone/<aws_route53_zone.wedding.zone_id>"
OTHER_ZONE = "arn:aws:route53:::hostedzone/ZOTHER"


def records(*names: str, types: tuple = ("A",)) -> dict:
    """The condition keys Route 53 sends with ChangeResourceRecordSets."""
    return {
        "route53:ChangeResourceRecordSetsNormalizedRecordNames": list(names),
        "route53:ChangeResourceRecordSetsRecordTypes": list(types),
        "route53:ChangeResourceRecordSetsActions": ["UPSERT"],
    }


class ProductionTrust(unittest.TestCase):
    role = ROOT.role(PRODUCTION)

    def test_trusts_deploy_production_from_main(self):
        self.assertTrue(self.role.trusts(sub("deploy-production.yml", MAIN)))

    def test_refuses_deploy_production_from_any_other_branch(self):
        self.assertFalse(self.role.trusts(sub("deploy-production.yml", "refs/heads/feature")))
        self.assertFalse(self.role.trusts(sub("deploy-production.yml", "refs/pull/7/merge")))

    def test_refuses_every_other_workflow_even_on_main(self):
        for workflow in ("deploy-staging.yml", "deploy-branch-staging.yml", "ci.yml", "evil.yml"):
            self.assertFalse(self.role.trusts(sub(workflow, MAIN)), workflow)

    def test_refuses_the_default_subject_without_workflow(self):
        self.assertFalse(self.role.trusts(f"repo:{REPO}:ref:{MAIN}"))

    def test_refuses_other_repositories_and_audiences(self):
        self.assertFalse(self.role.trusts(sub("deploy-production.yml", MAIN, "someone/fork", "someone@1/fork@2")))
        # Same names, other ids: a deleted and recreated repository or account is not trusted.
        self.assertFalse(self.role.trusts(sub("deploy-production.yml", MAIN, REPO, "jaishankarh@7228666/dj-wedding-planner-hub@9")))
        self.assertFalse(self.role.trusts(sub("deploy-production.yml", MAIN, REPO, "jaishankarh@1/dj-wedding-planner-hub@1495441903")))
        self.assertFalse(self.role.trusts(sub("deploy-production.yml", MAIN), aud="other"))


class StagingTrust(unittest.TestCase):
    role = ROOT.role(STAGING)

    def test_trusts_deploy_to_staging_on_main(self):
        self.assertTrue(self.role.trusts(sub("deploy-staging.yml", MAIN)))

    def test_trusts_deploy_branch_to_staging_on_any_branch(self):
        self.assertTrue(self.role.trusts(sub("deploy-branch-staging.yml", MAIN)))
        self.assertTrue(self.role.trusts(sub("deploy-branch-staging.yml", "refs/heads/ticket/64-x")))

    def test_refuses_other_workflows_and_pull_requests(self):
        self.assertFalse(self.role.trusts(sub("deploy-production.yml", MAIN)))
        self.assertFalse(self.role.trusts(sub("ci.yml", MAIN)))
        self.assertFalse(self.role.trusts(sub("deploy-staging.yml", "refs/heads/feature")))
        self.assertFalse(self.role.trusts(sub("deploy-branch-staging.yml", "refs/pull/3/merge")))
        self.assertFalse(self.role.trusts(sub("deploy-branch-staging.yml", "refs/tags/v1")))


class PlanTrust(unittest.TestCase):
    role = ROOT.role(PLAN)

    def test_trusts_ci_on_pull_requests(self):
        self.assertTrue(self.role.trusts(sub("ci.yml", "refs/pull/12/merge")))

    def test_refuses_deploy_workflows_and_other_repos(self):
        self.assertFalse(self.role.trusts(sub("deploy-production.yml", MAIN)))
        self.assertFalse(self.role.trusts(sub("deploy-staging.yml", "refs/pull/12/merge")))
        self.assertFalse(self.role.trusts(sub("ci.yml", "refs/pull/12/merge", "someone/fork")))


class SubjectClaim(unittest.TestCase):
    def test_repo_subject_claim_names_the_workflow_file_and_ref(self):
        templates = ROOT.resources["github_actions_repository_oidc_subject_claim_customization_template"]
        (template,) = templates.values()
        self.assertEqual(ROOT.resolve(template["repository"]), "dj-wedding-planner-hub")
        self.assertIs(template["use_default"], False)
        # The order the sub() helper above assumes.
        self.assertEqual(ROOT.resolve(template["include_claim_keys"]), ["repo", "ref", "job_workflow_ref"])

    def test_only_the_deploy_and_logs_roles_are_created(self):
        self.assertCountEqual(ROOT.role_names(), [PLAN, STAGING, PRODUCTION, LOGS_STAGING, LOGS_PRODUCTION])


class StagingPermissions(unittest.TestCase):
    role = ROOT.role(STAGING)

    def test_manages_staging_resources(self):
        r = self.role
        self.assertTrue(r.can("lambda:UpdateFunctionCode", arn("lambda", "function:wedding-staging-api")))
        self.assertTrue(r.can("s3:PutObject", "arn:aws:s3:::wedding-staging-public/index.html"))
        self.assertTrue(r.can("ecr:PutImage", arn("ecr", "repository/wedding-staging-api")))
        self.assertTrue(r.can("ssm:PutParameter", arn("ssm", "parameter/wedding/staging/db-app-url")))
        self.assertTrue(r.can("cloudfront:CreateInvalidation", f"arn:aws:cloudfront::{ACCOUNT_ID}:distribution/E1",
                              tagged("staging")))
        self.assertTrue(r.can("kms:Encrypt", arn("kms", "key/abc"), tagged("staging")))

    def test_uses_only_the_staging_state_file(self):
        r = self.role
        for obj in (STAGING_STATE, STAGING_LOCK):
            self.assertTrue(r.can("s3:GetObject", obj))
            self.assertTrue(r.can("s3:PutObject", obj))
        self.assertTrue(r.can("s3:DeleteObject", STAGING_LOCK))
        self.assertTrue(r.can("kms:GenerateDataKey", STATE_KEY))
        self.assertTrue(r.can("kms:Decrypt", STATE_KEY))
        for obj in (PRODUCTION_STATE, PRODUCTION_LOCK, f"arn:aws:s3:::{STATE_BUCKET}/bootstrap/terraform.tfstate"):
            for action in ("s3:GetObject", "s3:GetObjectVersion", "s3:PutObject", "s3:DeleteObject"):
                self.assertFalse(r.can(action, obj), f"{action} {obj}")

    def test_cannot_touch_production_resources(self):
        r = self.role
        self.assertFalse(r.can("lambda:UpdateFunctionCode", arn("lambda", "function:wedding-production-api")))
        self.assertFalse(r.can("lambda:InvokeFunction", arn("lambda", "function:wedding-production-ops")))
        self.assertFalse(r.can("s3:GetObject", "arn:aws:s3:::wedding-production-private/id-proofs/1.jpg"))
        self.assertFalse(r.can("s3:PutObject", "arn:aws:s3:::wedding-production-public/index.html"))
        self.assertFalse(r.can("ecr:PutImage", arn("ecr", "repository/wedding-production-api")))
        self.assertFalse(r.can("ssm:GetParameter", arn("ssm", "parameter/wedding/production/db-app-url")))
        self.assertFalse(r.can("ssm:PutParameter", arn("ssm", "parameter/wedding/production/db-app-url")))
        self.assertFalse(r.can("logs:GetLogEvents", arn("logs", "log-group:/aws/lambda/wedding-production-api:*")))
        dist = f"arn:aws:cloudfront::{ACCOUNT_ID}:distribution/E2"
        self.assertFalse(r.can("cloudfront:UpdateDistribution", dist, tagged("production")))
        self.assertFalse(r.can("cloudfront:CreateInvalidation", dist, tagged("production")))
        self.assertFalse(r.can("kms:Decrypt", arn("kms", "key/prod"), tagged("production")))
        self.assertFalse(r.can("iam:PassRole", f"arn:aws:iam::{ACCOUNT_ID}:role/wedding-production-api"))

    def test_cannot_change_bootstrap_or_escape_through_new_roles(self):
        r = self.role
        new_role = f"arn:aws:iam::{ACCOUNT_ID}:role/wedding-staging-api"
        self.assertTrue(r.can("iam:CreateRole", new_role, {"iam:PermissionsBoundary": STAGING_BOUNDARY}))
        self.assertFalse(r.can("iam:CreateRole", new_role))
        self.assertFalse(r.can("iam:CreateRole", new_role, {"iam:PermissionsBoundary": PRODUCTION_BOUNDARY}))
        self.assertFalse(r.can("iam:DeleteRolePermissionsBoundary", new_role))
        for role in (PLAN, STAGING, PRODUCTION, LOGS_STAGING, LOGS_PRODUCTION):
            self.assertFalse(r.can("iam:UpdateAssumeRolePolicy", f"arn:aws:iam::{ACCOUNT_ID}:role/{role}"))
        self.assertFalse(r.can("iam:CreatePolicyVersion", STAGING_BOUNDARY))
        self.assertFalse(r.can("kms:ScheduleKeyDeletion", STATE_KEY))
        self.assertFalse(r.can("s3:PutBucketPolicy", f"arn:aws:s3:::{STATE_BUCKET}"))
        self.assertFalse(r.can("s3:DeleteBucket", f"arn:aws:s3:::{STATE_BUCKET}"))

    def test_roles_it_creates_are_held_to_staging(self):
        boundary = ROOT.policy("wedding-boundary-staging")
        self.assertTrue(boundary.can("s3:GetObject", "arn:aws:s3:::wedding-staging-private/x"))
        self.assertTrue(boundary.can("ses:SendEmail", arn("ses", "identity/example.com")))
        self.assertFalse(boundary.can("s3:GetObject", "arn:aws:s3:::wedding-production-private/x"))
        self.assertFalse(boundary.can("lambda:InvokeFunction", arn("lambda", "function:wedding-production-ops")))
        self.assertFalse(boundary.can("ssm:GetParameter", arn("ssm", "parameter/wedding/production/db-app-url")))
        self.assertFalse(boundary.can("s3:GetObject", PRODUCTION_STATE))
        self.assertFalse(boundary.can("lambda:InvokeFunction",
                                      arn("lambda", "function:wedding-staging-api", "us-east-1"),
                                      {"aws:RequestedRegion": "us-east-1"}))

    def test_manages_the_docs_edge_function_and_key_store(self):
        """Spec 0.4 #95: CloudFront functions and key-value stores carry no tags, so they are
        allowed by name (functions) or id (stores); the stores' data API is global."""
        r = self.role
        us = {"aws:RequestedRegion": "us-east-1"}
        fn = f"arn:aws:cloudfront::{ACCOUNT_ID}:function/wedding-staging-docs-pass"
        kvs = f"arn:aws:cloudfront::{ACCOUNT_ID}:key-value-store/abc-123"
        self.assertTrue(r.can("cloudfront:CreateFunction", fn))
        self.assertTrue(r.can("cloudfront:PublishFunction", fn))
        self.assertTrue(r.can("cloudfront:CreateKeyValueStore", kvs))
        self.assertTrue(r.can("cloudfront-keyvaluestore:PutKey", kvs, us))
        self.assertTrue(r.can("cloudfront-keyvaluestore:DeleteKey", kvs, us))
        self.assertFalse(r.can("cloudfront:UpdateFunction",
                               f"arn:aws:cloudfront::{ACCOUNT_ID}:function/wedding-production-docs-pass"))
        self.assertFalse(r.can("cloudfront:DeleteFunction",
                               f"arn:aws:cloudfront::{ACCOUNT_ID}:function/wedding-production-docs-pass"))

    def test_manages_the_app_routes_edge_function(self):
        """Ticket #101: the app distribution's single-page-app fallback is a CloudFront
        function named wedding-staging-app-routes; the staging role may create, publish
        and attach it, never production's."""
        r = self.role
        mine = f"arn:aws:cloudfront::{ACCOUNT_ID}:function/wedding-staging-app-routes"
        theirs = f"arn:aws:cloudfront::{ACCOUNT_ID}:function/wedding-production-app-routes"
        for action in ("cloudfront:CreateFunction", "cloudfront:UpdateFunction", "cloudfront:PublishFunction",
                       "cloudfront:DescribeFunction", "cloudfront:DeleteFunction"):
            self.assertTrue(r.can(action, mine), action)
            self.assertFalse(r.can(action, theirs), action)
        dist = f"arn:aws:cloudfront::{ACCOUNT_ID}:distribution/E1"
        self.assertTrue(r.can("cloudfront:UpdateDistribution", dist, tagged("staging")))

    def test_manages_the_backup_job_alerts_topic_and_alarms(self):
        """Spec 0.3 #121: the backup module adds an Object Lock bucket, a function, a schedule,
        an SNS alerts topic and two CloudWatch alarms, all named wedding-staging-*; the role
        gets exactly the topic and alarm kinds it lacked, by name, and nothing of production's."""
        r = self.role
        bucket = "arn:aws:s3:::wedding-staging-backups-111122223333"
        for action in ("s3:CreateBucket", "s3:PutBucketObjectLockConfiguration", "s3:PutLifecycleConfiguration",
                       "s3:PutBucketPolicy", "s3:PutEncryptionConfiguration"):
            self.assertTrue(r.can(action, bucket), action)
        topic = arn("sns", "wedding-staging-alerts")
        for action in ("sns:CreateTopic", "sns:Subscribe", "sns:SetTopicAttributes", "sns:TagResource",
                       "sns:DeleteTopic", "sns:Unsubscribe"):
            self.assertTrue(r.can(action, topic), action)
        alarm = arn("cloudwatch", "alarm:wedding-staging-backup-failed")
        for action in ("cloudwatch:PutMetricAlarm", "cloudwatch:DeleteAlarms", "cloudwatch:TagResource"):
            self.assertTrue(r.can(action, alarm), action)
        self.assertTrue(r.can("lambda:InvokeFunction", arn("lambda", "function:wedding-staging-backup")))
        self.assertTrue(r.can("scheduler:CreateSchedule", arn("scheduler", "schedule/wedding-staging-schedules/wedding-staging-backup")))

        self.assertFalse(r.can("sns:Subscribe", arn("sns", "wedding-production-alerts")))
        self.assertFalse(r.can("cloudwatch:DeleteAlarms", arn("cloudwatch", "alarm:wedding-production-backup-failed")))
        self.assertFalse(r.can("sns:CreateTopic", arn("sns", "someone-elses-topic")))
        self.assertFalse(r.can("cloudwatch:PutMetricAlarm", arn("cloudwatch", "alarm:someone-elses-alarm")))
        self.assertFalse(r.can("lambda:InvokeFunction", arn("lambda", "function:wedding-production-backup")))
        self.assertFalse(r.can("s3:GetObject", "arn:aws:s3:::wedding-production-backups-111122223333/db-backups/latest.json"))
        self.assertFalse(r.can("s3:PutBucketObjectLockConfiguration", "arn:aws:s3:::wedding-production-backups-111122223333"))

    def test_manages_the_ses_delivery_events_rule(self):
        """Spec 4.5 #192: one EventBridge rule per stack on the default bus, staging's only by name."""
        r = self.role
        for action in ("events:PutRule", "events:PutTargets", "events:DescribeRule", "events:RemoveTargets",
                       "events:DeleteRule", "events:TagResource", "events:ListTargetsByRule"):
            self.assertTrue(r.can(action, arn("events", "rule/wedding-staging-ses-events")), action)
            self.assertFalse(r.can(action, arn("events", "rule/wedding-production-ses-events")), action)
        self.assertFalse(r.can("events:PutRule", arn("events", "rule/someone-elses")))
        self.assertFalse(r.can("events:PutPermission", arn("events", "event-bus/default")))

    def test_backup_function_role_reaches_only_staging(self):
        boundary = ROOT.policy("wedding-boundary-staging")
        self.assertTrue(boundary.can("ssm:GetParameter", arn("ssm", "parameter/wedding/staging/backup/database-url")))
        self.assertFalse(boundary.can("ssm:GetParameter", arn("ssm", "parameter/wedding/production/backup/database-url")))
        self.assertFalse(boundary.can("s3:PutObject", "arn:aws:s3:::wedding-production-backups-111122223333/db-backups/x"))

    def test_staging_deploys_may_publish_to_the_docs_bucket_only_in_staging(self):
        self.assertTrue(self.role.can("s3:PutObject", "arn:aws:s3:::wedding-staging-docs-1/index.html"))
        self.assertFalse(self.role.can("s3:PutObject", "arn:aws:s3:::wedding-production-docs-1/index.html"))

    def test_staging_dns_records_only(self):
        zone = WEDDING_ZONE
        self.assertTrue(self.role.can("route53:ChangeResourceRecordSets", zone, records("staging.thedjwedding.com")))
        self.assertFalse(self.role.can("route53:ChangeResourceRecordSets", zone, records("thedjwedding.com")))
        self.assertFalse(self.role.can("route53:ChangeResourceRecordSets", zone,
                                       records("staging.thedjwedding.com", "www.thedjwedding.com")))


class ProductionPermissions(unittest.TestCase):
    role = ROOT.role(PRODUCTION)

    def test_deploys_production(self):
        r = self.role
        self.assertTrue(r.can("lambda:UpdateFunctionCode", arn("lambda", "function:wedding-production-api")))
        self.assertTrue(r.can("cloudfront:UpdateDistribution", f"arn:aws:cloudfront::{ACCOUNT_ID}:distribution/E2"))
        self.assertTrue(r.can("acm:RequestCertificate", "*", {"aws:RequestedRegion": "us-east-1"}))
        for obj in (PRODUCTION_STATE, PRODUCTION_LOCK):
            self.assertTrue(r.can("s3:PutObject", obj))
        self.assertTrue(r.can("kms:GenerateDataKey", STATE_KEY))
        new_role = f"arn:aws:iam::{ACCOUNT_ID}:role/wedding-production-api"
        self.assertTrue(r.can("iam:CreateRole", new_role, {"iam:PermissionsBoundary": PRODUCTION_BOUNDARY}))

    def test_manages_the_backup_job_alerts_topic_and_alarms(self):
        r = self.role
        self.assertTrue(r.can("sns:CreateTopic", arn("sns", "wedding-production-alerts")))
        self.assertTrue(r.can("cloudwatch:PutMetricAlarm", arn("cloudwatch", "alarm:wedding-production-backup-failed")))
        self.assertTrue(r.can("s3:PutBucketObjectLockConfiguration", "arn:aws:s3:::wedding-production-backups-111122223333"))
        self.assertTrue(r.can("lambda:InvokeFunction", arn("lambda", "function:wedding-production-backup")))
        self.assertTrue(r.can("iam:PutRolePolicy", f"arn:aws:iam::{ACCOUNT_ID}:role/wedding-production-scheduler"))

    def test_manages_the_app_routes_edge_function(self):
        fn = f"arn:aws:cloudfront::{ACCOUNT_ID}:function/wedding-production-app-routes"
        for action in ("cloudfront:CreateFunction", "cloudfront:UpdateFunction", "cloudfront:PublishFunction"):
            self.assertTrue(self.role.can(action, fn), action)

    def test_publishes_docs_to_the_key_store_through_the_global_api(self):
        self.assertTrue(self.role.can("cloudfront-keyvaluestore:PutKey",
                                      f"arn:aws:cloudfront::{ACCOUNT_ID}:key-value-store/abc-123",
                                      {"aws:RequestedRegion": "us-east-1"}))

    def test_stays_in_mumbai(self):
        self.assertFalse(self.role.can("lambda:CreateFunction", arn("lambda", "function:x", "us-east-1"),
                                       {"aws:RequestedRegion": "us-east-1"}))
        self.assertFalse(self.role.can("s3:CreateBucket", "arn:aws:s3:::wedding-production-x",
                                       {"aws:RequestedRegion": "eu-west-1"}))

    def test_cannot_change_its_own_trust_or_the_bootstrap(self):
        r = self.role
        for role in (PLAN, STAGING, PRODUCTION, LOGS_STAGING, LOGS_PRODUCTION):
            role_arn = f"arn:aws:iam::{ACCOUNT_ID}:role/{role}"
            for action in ("iam:UpdateAssumeRolePolicy", "iam:AttachRolePolicy", "iam:PutRolePolicy", "iam:DeleteRole"):
                self.assertFalse(r.can(action, role_arn), f"{action} {role}")
        self.assertFalse(r.can("iam:CreatePolicyVersion", STAGING_BOUNDARY))
        self.assertFalse(r.can("iam:CreatePolicyVersion", PRODUCTION_BOUNDARY))
        self.assertFalse(r.can("iam:DeleteOpenIDConnectProvider",
                               f"arn:aws:iam::{ACCOUNT_ID}:oidc-provider/token.actions.githubusercontent.com"))
        self.assertFalse(r.can("s3:DeleteBucket", f"arn:aws:s3:::{STATE_BUCKET}"))
        self.assertFalse(r.can("s3:PutBucketVersioning", f"arn:aws:s3:::{STATE_BUCKET}"))
        self.assertFalse(r.can("kms:ScheduleKeyDeletion", STATE_KEY))
        self.assertFalse(r.can("kms:PutKeyPolicy", STATE_KEY))
        self.assertFalse(r.can("s3:PutObject", STAGING_STATE))
        self.assertFalse(r.can("s3:PutObject", f"arn:aws:s3:::{STATE_BUCKET}/bootstrap/terraform.tfstate"))

    def test_cannot_escape_through_new_or_existing_roles_or_users(self):
        r = self.role
        new_role = f"arn:aws:iam::{ACCOUNT_ID}:role/wedding-production-api"
        self.assertFalse(r.can("iam:CreateRole", new_role))
        self.assertFalse(r.can("iam:DeleteRolePermissionsBoundary", new_role))
        someone_elses = f"arn:aws:iam::{ACCOUNT_ID}:role/Admin"
        self.assertFalse(r.can("iam:UpdateAssumeRolePolicy", someone_elses))
        self.assertFalse(r.can("iam:AttachRolePolicy", someone_elses))
        self.assertFalse(r.can("iam:CreateAccessKey", f"arn:aws:iam::{ACCOUNT_ID}:user/anyone"))
        self.assertFalse(r.can("iam:CreateUser", f"arn:aws:iam::{ACCOUNT_ID}:user/anyone"))

    def test_roles_it_creates_keep_the_same_limits(self):
        boundary = ROOT.policy("wedding-boundary-production")
        self.assertTrue(boundary.can("s3:GetObject", "arn:aws:s3:::wedding-production-private/x"))
        self.assertFalse(boundary.can("iam:UpdateAssumeRolePolicy", f"arn:aws:iam::{ACCOUNT_ID}:role/{PRODUCTION}"))
        self.assertFalse(boundary.can("iam:CreateRole", f"arn:aws:iam::{ACCOUNT_ID}:role/wedding-production-x"))
        self.assertFalse(boundary.can("kms:ScheduleKeyDeletion", STATE_KEY))


class PlanPermissions(unittest.TestCase):
    role = ROOT.role(PLAN)

    def test_reads_both_state_files_without_locking(self):
        r = self.role
        for obj in (STAGING_STATE, PRODUCTION_STATE):
            self.assertTrue(r.can("s3:GetObject", obj))
            self.assertFalse(r.can("s3:PutObject", obj))
        self.assertFalse(r.can("s3:PutObject", PRODUCTION_LOCK))
        self.assertTrue(r.can("kms:Decrypt", STATE_KEY))
        self.assertFalse(r.can("kms:Encrypt", STATE_KEY))
        self.assertTrue(r.can("lambda:GetFunctionConfiguration", arn("lambda", "function:wedding-production-api")))

    def test_may_make_a_data_key_from_the_state_key_only(self):
        """The plan comment on #371 to #374: the state's key provider calls kms:GenerateDataKey whenever tofu
        opens the encrypted state, a plan included. With no s3:PutObject the role still can't write a state."""
        r = self.role
        self.assertTrue(r.can("kms:GenerateDataKey", STATE_KEY))
        self.assertFalse(r.can("kms:GenerateDataKey", arn("kms", "key/other")))
        self.assertFalse(r.can("kms:GenerateDataKey", arn("kms", "key/prod"), tagged("production")))

    def test_changes_nothing_and_reads_no_data(self):
        r = self.role
        self.assertFalse(r.can("lambda:UpdateFunctionCode", arn("lambda", "function:wedding-staging-api")))
        self.assertFalse(r.can("s3:GetObject", "arn:aws:s3:::wedding-production-private/id-proofs/1.jpg"))
        self.assertFalse(r.can("ssm:GetParameter", arn("ssm", "parameter/wedding/production/db-app-url")))
        self.assertFalse(r.can("logs:GetLogEvents", arn("logs", "log-group:/aws/lambda/wedding-production-api:*")))
        self.assertFalse(r.can("kms:Decrypt", arn("kms", "key/prod"), tagged("production")))


def log_group(name: str, region: str = "ap-south-1") -> str:
    return arn("logs", f"log-group:{name}", region)


# Ticket #159: the Read logs workflow on main reads one Environment's CloudWatch logs.
# Logs are scrubbed at the source (ADR-021, amended); the roles read nothing else.
LOGS_ACTIONS = ("logs:StartQuery", "logs:GetQueryResults", "logs:StopQuery",
                "logs:FilterLogEvents", "logs:DescribeLogGroups")


class LogsTrust(unittest.TestCase):
    def test_each_logs_role_trusts_only_read_logs_on_main(self):
        for name in (LOGS_STAGING, LOGS_PRODUCTION):
            role = ROOT.role(name)
            self.assertTrue(role.trusts(sub("read-logs.yml", MAIN)), name)
            for ref in ("refs/heads/feature", "refs/pull/3/merge", "refs/tags/v1"):
                self.assertFalse(role.trusts(sub("read-logs.yml", ref)), f"{name} {ref}")
            for workflow in ("deploy-production.yml", "deploy-staging.yml", "deploy-branch-staging.yml",
                             "ci.yml", "evil.yml"):
                self.assertFalse(role.trusts(sub(workflow, MAIN)), f"{name} {workflow}")
            self.assertFalse(role.trusts(sub("read-logs.yml", MAIN, "someone/fork", "someone@1/fork@2")), name)
            self.assertFalse(role.trusts(sub("read-logs.yml", MAIN), aud="other"), name)

    def test_no_deploy_or_plan_role_trusts_read_logs(self):
        for name in (PLAN, STAGING, PRODUCTION):
            self.assertFalse(ROOT.role(name).trusts(sub("read-logs.yml", MAIN)), name)


class LogsPermissions(unittest.TestCase):
    def _check(self, name, env, other):
        r = ROOT.role(name)
        mine = log_group(f"/aws/lambda/wedding-{env}-api")
        for group in (mine, log_group(f"/aws/lambda/wedding-{env}-ops"), log_group(f"/aws/lambda/wedding-{env}-job-x")):
            self.assertTrue(r.can("logs:StartQuery", group), group)
            self.assertTrue(r.can("logs:FilterLogEvents", group), group)
        # Query ids carry no resource in IAM: these two take "*".
        self.assertTrue(r.can("logs:GetQueryResults", "*"))
        self.assertTrue(r.can("logs:StopQuery", "*"))
        theirs = log_group(f"/aws/lambda/wedding-{other}-api")
        for group in (theirs, log_group("/aws/lambda/anything-else"), log_group("/aws/cloudtrail/x")):
            self.assertFalse(r.can("logs:StartQuery", group), group)
            self.assertFalse(r.can("logs:FilterLogEvents", group), group)
        return r, mine

    def test_staging_reads_only_staging_logs(self):
        self._check(LOGS_STAGING, "staging", "production")

    def test_production_reads_only_production_logs(self):
        self._check(LOGS_PRODUCTION, "production", "staging")

    def test_each_logs_role_may_list_log_groups_in_mumbai(self):
        """Read logs run 50887818620: the tool first finds its log groups with DescribeLogGroups, and AWS
        checks that list call against the account's empty log-group ARN, never the prefix asked for. An Allow
        on /aws/lambda/wedding-<env>-* alone is refused. The list shows names only: reading stays per Environment."""
        listing = f"arn:aws:logs:ap-south-1:{ACCOUNT_ID}:log-group::log-stream:"
        for name, boundary in ((LOGS_STAGING, "wedding-boundary-staging"),
                               (LOGS_PRODUCTION, "wedding-boundary-production")):
            r = ROOT.role(name)
            self.assertTrue(r.can("logs:DescribeLogGroups", listing), name)
            self.assertTrue(ROOT.policy(boundary).can("logs:DescribeLogGroups", listing), boundary)
            for action in ("logs:StartQuery", "logs:FilterLogEvents", "logs:GetLogEvents",
                           "logs:DescribeLogStreams", "logs:PutQueryDefinition"):
                self.assertFalse(r.can(action, listing), f"{name} {action}")
            self.assertFalse(r.can("logs:DescribeLogGroups", listing.replace("ap-south-1", "us-east-1"),
                                   {"aws:RequestedRegion": "us-east-1"}), name)

    def test_nothing_beyond_the_five_log_reads(self):
        for name, env in ((LOGS_STAGING, "staging"), (LOGS_PRODUCTION, "production")):
            r = ROOT.role(name)
            group = log_group(f"/aws/lambda/wedding-{env}-api")
            for action in ("logs:GetLogEvents", "logs:StartLiveTail", "logs:GetLogRecord", "logs:PutLogEvents",
                           "logs:DeleteLogGroup", "logs:PutRetentionPolicy", "logs:CreateExportTask",
                           "logs:PutSubscriptionFilter", "logs:*"):
                self.assertFalse(r.can(action, group), f"{name} {action}")
            for action, resource in (
                ("ssm:GetParameter", arn("ssm", f"parameter/wedding/{env}/db-app-url")),
                ("s3:GetObject", f"arn:aws:s3:::wedding-{env}-private/id-proofs/1.jpg"),
                ("s3:GetObject", PRODUCTION_STATE),
                ("kms:Decrypt", STATE_KEY),
                ("lambda:InvokeFunction", arn("lambda", f"function:wedding-{env}-ops")),
                ("lambda:GetFunctionConfiguration", arn("lambda", f"function:wedding-{env}-api")),
                ("secretsmanager:GetSecretValue", arn("secretsmanager", "secret:x")),
                ("iam:PassRole", f"arn:aws:iam::{ACCOUNT_ID}:role/wedding-{env}-api"),
                ("sts:AssumeRole", f"arn:aws:iam::{ACCOUNT_ID}:role/{STAGING}"),
            ):
                self.assertFalse(r.can(action, resource), f"{name} {action}")
            self.assertEqual(r.policy.managed, [], "no managed policy: only the listed log reads")

    def test_mumbai_only(self):
        for name, env in ((LOGS_STAGING, "staging"), (LOGS_PRODUCTION, "production")):
            r = ROOT.role(name)
            away = {"aws:RequestedRegion": "us-east-1"}
            for action in LOGS_ACTIONS:
                self.assertFalse(r.can(action, log_group(f"/aws/lambda/wedding-{env}-api", "us-east-1"), away),
                                 f"{name} {action}")
                self.assertFalse(r.can(action, "*", away), f"{name} {action}")

    def test_held_by_its_environment_boundary(self):
        self.assertEqual(ROOT.role(LOGS_STAGING).permissions_boundary, "<aws_iam_policy.staging_boundary.arn>")
        self.assertEqual(ROOT.role(LOGS_PRODUCTION).permissions_boundary, "<aws_iam_policy.production_boundary.arn>")


class SesSuppressionAndListManagement(unittest.TestCase):
    """ADR-029 (2026-12-23): unsubscribe and suppression are SES's, set once for the account."""

    def test_bounces_and_complaints_go_to_the_account_suppression_list(self):
        (body,) = ROOT.resources["aws_sesv2_account_suppression_attributes"].values()
        self.assertEqual(sorted(body["suppressed_reasons"]), ["BOUNCE", "COMPLAINT"])

    def test_one_contact_list_with_a_topic_for_each_environment_that_is_never_destroyed(self):
        (body,) = ROOT.resources["aws_sesv2_contact_list"].values()
        self.assertEqual(ROOT.resolve(body["contact_list_name"]), "wedding")
        topics = {ROOT.resolve(t["topic_name"]): t["default_subscription_status"] for t in body["topic"]}
        self.assertEqual(topics, {"invitations": "OPT_IN", "staging-test": "OPT_IN"})
        self.assertTrue(body["lifecycle"][0]["prevent_destroy"])

    def test_each_environment_is_told_its_list_and_topic_on_both_parameter_paths(self):
        self.assertEqual(ROOT.locals["ses_topics"], {"production": "invitations", "staging": "staging-test"})
        written = (ROOT.directory / "ses.tf").read_text()
        for promised in (
            'for environment, topic in local.ses_topics', '["/wedding/${environment}", "/wedding/${environment}/ops"]',
            '"${path}/ses-contact-list"  = local.ses_contact_list', '"${path}/ses-contact-topic" = topic',
        ):
            self.assertIn(promised, written)
        (parameters,) = [b for b in ROOT.resources["aws_ssm_parameter"].values() if "ses_list" in b["for_each"]]
        self.assertEqual(parameters["value"], "${each.value}")

    def test_no_deploy_role_can_change_them(self):
        for name in (STAGING, PRODUCTION):
            role = ROOT.role(name)
            for action, resource in (
                ("ses:PutAccountSuppressionAttributes", "*"),
                ("ses:DeleteContactList", arn("ses", "contact-list/wedding")),
                ("ses:UpdateContactList", arn("ses", "contact-list/wedding")),
                ("ses:CreateContactList", arn("ses", "contact-list/wedding")),
            ):
                self.assertFalse(role.can(action, resource), f"{name} {action}")


class PolicySizes(unittest.TestCase):
    """IAM refuses a policy over its size limit (LimitExceeded), which only the real apply would show.
    Characters are counted without whitespace. Each stays at least 5% under, so a small change fits."""

    INLINE = 10240  # all of one role's inline policies together
    MANAGED = 6144
    TRUST = 2048
    BUCKET = 20 * 1024
    HEADROOM = 0.95

    def size(self, reference: str) -> int:
        name = re.fullmatch(r"\$\{data\.aws_iam_policy_document\.(\w+)(?:\[each\.key\])?\.json\}", reference).group(1)
        return len(re.sub(r"\s", "", ROOT.rendered(name)))

    def assert_fits(self, what: str, size: int, limit: int):
        with self.subTest(what):
            self.assertLessEqual(size, int(limit * self.HEADROOM), f"{what}: {size} of {limit}")

    def test_each_roles_inline_policies_fit_together(self):
        for key, role in ROOT.resources["aws_iam_role"].items():
            total = sum(self.size(p["policy"]) for p in ROOT.resources["aws_iam_role_policy"].values()
                        if p["role"].startswith("${aws_iam_role." + key + "."))
            self.assert_fits(f"inline policies of {key}", total, self.INLINE)

    def test_managed_policies_fit(self):
        for key, policy in ROOT.resources["aws_iam_policy"].items():
            self.assert_fits(f"managed policy {key}", self.size(policy["policy"]), self.MANAGED)

    def test_trust_policies_fit(self):
        for key, role in ROOT.resources["aws_iam_role"].items():
            self.assert_fits(f"trust policy of {key}", self.size(role["assume_role_policy"]), self.TRUST)

    def test_bucket_policies_fit(self):
        for key, policy in ROOT.resources["aws_s3_bucket_policy"].items():
            self.assert_fits(f"bucket policy {key}", self.size(policy["policy"]), self.BUCKET)


class PolicyArns(unittest.TestCase):
    """IAM refuses a policy naming a badly formed ARN (MalformedPolicyDocument), which only the real apply
    would show: an IAM ARN's resource must be `*`, `root` or start with its kind."""

    IAM_KINDS = ("user/", "role/", "policy/", "group/", "instance-profile/", "mfa/", "oidc-provider/",
                 "saml-provider/", "server-certificate/")

    def test_every_iam_arn_names_its_kind_of_resource(self):
        documents = [name for name in ROOT.data["aws_iam_policy_document"]]
        checked = 0
        for name in documents:
            for found in re.findall(r'"(arn:aws[\w-]*:iam:[^"]*)"', ROOT.rendered(name)):
                resource = found.split(":", 5)[5]
                checked += 1
                with self.subTest(document=name, arn=found):
                    self.assertTrue(resource in ("*", "root") or resource.startswith(self.IAM_KINDS), found)
        self.assertGreater(checked, 0)


class RegionStateAndSecrets(unittest.TestCase):
    def test_everything_is_in_mumbai(self):
        providers = [p["aws"] for p in ROOT.raw["provider"] if "aws" in p]
        self.assertEqual(len(providers), 1, "one AWS provider, no aliases in other regions")
        self.assertEqual(ROOT.resolve(providers[0]["region"]), "ap-south-1")
        text = "\n".join(path.read_text() for path in ROOT.files)
        # ap-south-2 (Hyderabad) appears only for Bedrock's India inference profile (ADR-025, below).
        other = set(re.findall(r"\b(?:us|eu|ap|sa|ca|me|af|il|mx)-[a-z]+-\d\b", text)) - {"ap-south-1", "us-east-1", "ap-south-2"}
        self.assertEqual(other, set())

    def test_hyderabad_is_reachable_only_for_a_model_call(self):
        """Spec 7.2 (#256), ADR-025: the India inference profile runs its model in Mumbai or
        Hyderabad, and the second hop is authorized in Hyderabad. Only `bedrock:InvokeModel` may be
        called there; nothing else, and no model call anywhere outside India."""
        hyderabad = {"aws:RequestedRegion": "ap-south-2"}
        for name in ("wedding-boundary-staging", "wedding-boundary-production"):
            boundary = ROOT.policy(name)
            model = "arn:aws:bedrock:{}::foundation-model/anthropic.claude-test-v1:0"
            self.assertTrue(boundary.can("bedrock:InvokeModel", model.format("ap-south-1")), name)
            self.assertTrue(boundary.can("bedrock:InvokeModel", model.format("ap-south-2"), hyderabad), name)
            for action in ("bedrock:InvokeModelWithResponseStream", "bedrock:CreateModelCustomizationJob",
                           "s3:GetObject", "lambda:InvokeFunction", "ssm:GetParameter"):
                self.assertFalse(boundary.can(action, "*", hyderabad), f"{name}: {action}")
            for region in ("ap-southeast-1", "us-east-1", "eu-west-1"):
                self.assertFalse(boundary.can("bedrock:InvokeModel", model.format(region), {"aws:RequestedRegion": region}),
                                 f"{name}: {region}")

    def test_a_model_call_leaves_india_only_through_a_claude_global_profile(self):
        """ADR-018 §4, Spec 6c.1 (#310): the Headcount fallback. A global profile's destination is
        authorized with no region of its own ("unspecified")."""
        profile = f"arn:aws:bedrock:ap-south-1:{ACCOUNT_ID}:inference-profile/{{}}.anthropic.claude-test-v1:0"
        model = "arn:aws:bedrock:::foundation-model/anthropic.claude-test-v1:0"
        away = {"aws:RequestedRegion": "unspecified"}
        for name in ("wedding-boundary-staging", "wedding-boundary-production"):
            boundary = ROOT.policy(name)
            through = {**away, "bedrock:InferenceProfileArn": profile.format("global")}
            self.assertTrue(boundary.can("bedrock:InvokeModel", model, through), name)
            for geography in ("apac", "us", "eu"):
                other = {**away, "bedrock:InferenceProfileArn": profile.format(geography)}
                self.assertFalse(boundary.can("bedrock:InvokeModel", model, other), f"{name}: {geography}")
            self.assertFalse(boundary.can("bedrock:InvokeModel", model, away), name)
            self.assertFalse(boundary.can("s3:GetObject", "*", through), name)

    def test_state_bucket_is_versioned_private_encrypted_and_kept(self):
        r = ROOT.resources
        self.assertEqual(ROOT.resolve(r["aws_s3_bucket"]["state"]["bucket"]), STATE_BUCKET)
        self.assertEqual(r["aws_s3_bucket"]["state"]["lifecycle"][0]["prevent_destroy"], True)
        self.assertEqual(r["aws_kms_key"]["state"]["lifecycle"][0]["prevent_destroy"], True)
        self.assertEqual(r["aws_kms_key"]["state"]["enable_key_rotation"], True)
        status = r["aws_s3_bucket_versioning"]["state"]["versioning_configuration"][0]["status"]
        self.assertEqual(status, "Enabled")
        block = r["aws_s3_bucket_public_access_block"]["state"]
        for flag in ("block_public_acls", "block_public_policy", "ignore_public_acls", "restrict_public_buckets"):
            self.assertIs(block[flag], True, flag)
        sse = r["aws_s3_bucket_server_side_encryption_configuration"]["state"]["rule"][0]
        self.assertEqual(sse["apply_server_side_encryption_by_default"][0]["sse_algorithm"], "aws:kms")

    def test_no_secrets_in_code(self):
        # `tofu init` fills .terraform/ with binary provider plugins (git-ignored); they are not our code.
        files = [p for p in ROOT.directory.rglob("*")
                 if p.is_file() and "tests" not in p.parts and ".terraform" not in p.parts]
        text = "\n".join(p.read_text(errors="replace") for p in files)
        for pattern in (r"AKIA[0-9A-Z]{16}", r"gh[pousr]_[A-Za-z0-9]{20,}", r"github_pat_", r"-----BEGIN",
                        r"(?i)\b(token|password|secret_key)\s*=\s*\""):
            self.assertIsNone(re.search(pattern, text), pattern)
        for provider in ROOT.raw["provider"]:
            self.assertNotIn("token", provider.get("github", {}))

    def test_no_secret_values_reach_state(self):
        # Secrets are entered by hand into SSM; the bootstrap must not manage any.
        for rtype in ("aws_secretsmanager_secret_version", "aws_iam_access_key", "aws_iam_user", "github_actions_secret"):
            self.assertNotIn(rtype, ROOT.resources)
        # The one kind of parameter it writes: plain names of SES's contact list and topics (ses.tf), no secret.
        self.assertEqual(list(ROOT.resources["aws_ssm_parameter"]), ["ses_list"])
        self.assertEqual(ROOT.resources["aws_ssm_parameter"]["ses_list"]["type"], "String")
        for name in ROOT.variables:
            self.assertNotRegex(name, r"(?i)token|secret|password|key")


class WeddingDomain(unittest.TestCase):
    """The wedding domain's DNS and mail identity live in the bootstrap (#225): account-wide,
    shared by both stacks, applied from CloudShell."""

    r = ROOT.resources

    def test_domain_is_thedjwedding_com(self):
        self.assertEqual(ROOT.variables["domain"], "thedjwedding.com")

    def test_hosted_zone_for_the_domain_is_kept(self):
        zone = self.r["aws_route53_zone"]["wedding"]
        self.assertEqual(ROOT.resolve(zone["name"]), "thedjwedding.com")
        self.assertIs(zone["lifecycle"][0]["prevent_destroy"], True)

    def test_outputs_the_zone_id_and_the_four_nameservers(self):
        outputs = {k: v for block in ROOT.raw["output"] for k, v in block.items()}
        self.assertEqual(outputs["wedding_zone_id"]["value"], "${aws_route53_zone.wedding.zone_id}")
        self.assertEqual(outputs["nameservers"]["value"], "${aws_route53_zone.wedding.name_servers}")

    def test_caa_allows_only_amazon_and_no_wildcards(self):
        caa = [b for b in self.r["aws_route53_record"].values() if b["type"] == "CAA"]
        self.assertEqual(len(caa), 1)
        self.assertEqual(ROOT.resolve(caa[0]["name"]), "thedjwedding.com")
        values = ROOT.resolve(caa[0]["records"])
        issuers = {v.split(" ", 2)[2].strip('\\"') for v in values if " issue " in v}
        self.assertEqual(issuers, {"amazon.com", "amazontrust.com", "awstrust.com", "amazonaws.com"})
        self.assertIn('0 issuewild ";"', [v.replace('\\"', '"') for v in values])

    def test_ses_identity_for_the_domain_with_dkim(self):
        identity = self.r["aws_sesv2_email_identity"]["wedding"]
        self.assertEqual(ROOT.resolve(identity["email_identity"]), "thedjwedding.com")
        dkim = self.r["aws_route53_record"]["dkim"]
        self.assertEqual(dkim["count"], 3)
        self.assertEqual(dkim["type"], "CNAME")
        self.assertIn("._domainkey.", dkim["name"])
        self.assertIn("dkim.amazonses.com", dkim["records"][0])

    def test_custom_mail_from_with_mx_and_spf(self):
        mail_from = self.r["aws_sesv2_email_identity_mail_from_attributes"]["wedding"]
        self.assertEqual(ROOT.resolve(mail_from["mail_from_domain"]), "mail.thedjwedding.com")
        mx = self.r["aws_route53_record"]["mail_from_mx"]
        self.assertEqual(ROOT.resolve(mx["name"]), "mail.thedjwedding.com")
        self.assertEqual(ROOT.resolve(mx["records"]), ["10 feedback-smtp.ap-south-1.amazonses.com"])
        spf = self.r["aws_route53_record"]["mail_from_spf"]
        self.assertEqual(spf["type"], "TXT")
        self.assertEqual(ROOT.resolve(spf["records"]), ["v=spf1 include:amazonses.com ~all"])

    def test_dmarc_reports_only_with_none_policy_and_no_address_in_the_repo(self):
        dmarc = self.r["aws_route53_record"]["dmarc"]
        self.assertEqual(ROOT.resolve(dmarc["name"]), "_dmarc.thedjwedding.com")
        self.assertIn("v=DMARC1; p=none", ROOT.locals["dmarc"])
        self.assertEqual(ROOT.variables["dmarc_report_email"], "")
        text = "\n".join(p.read_text() for p in ROOT.files)
        self.assertNotRegex(text, r"mailto:[^$]")


class DomainPermissions(unittest.TestCase):
    """Deploys write their own hosts' records in the wedding zone only; the zone itself and
    the bootstrap's mail and CAA records are the bootstrap's (#225)."""

    staging = ROOT.role(STAGING)
    production = ROOT.role(PRODUCTION)
    plan = ROOT.role(PLAN)
    change = "route53:ChangeResourceRecordSets"

    def test_production_writes_its_hosts_and_certificate_records(self):
        p = self.production
        self.assertTrue(p.can(self.change, WEDDING_ZONE, records("thedjwedding.com", types=("A", "AAAA"))))
        self.assertTrue(p.can(self.change, WEDDING_ZONE, records("docs.thedjwedding.com")))
        self.assertTrue(p.can(self.change, WEDDING_ZONE, records("_abc.docs.thedjwedding.com", types=("CNAME",))))

    def test_staging_writes_its_certificate_records(self):
        s = self.staging
        self.assertTrue(s.can(self.change, WEDDING_ZONE, records("_abc.staging.thedjwedding.com", types=("CNAME",))))
        self.assertTrue(s.can(self.change, WEDDING_ZONE, records("_abc.docs.staging.thedjwedding.com", types=("CNAME",))))

    def test_no_deploy_writes_records_in_another_zone(self):
        for role in (self.staging, self.production):
            self.assertFalse(role.can(self.change, OTHER_ZONE, records("staging.thedjwedding.com")))

    def test_no_deploy_touches_the_mail_or_caa_records(self):
        for role in (self.staging, self.production):
            for name, kind in (("thedjwedding.com", "CAA"), ("mail.thedjwedding.com", "MX"),
                               ("mail.thedjwedding.com", "TXT"), ("_dmarc.thedjwedding.com", "TXT"),
                               ("abc._domainkey.thedjwedding.com", "CNAME"), ("thedjwedding.com", "NS"),
                               ("staging.thedjwedding.com", "TXT")):
                self.assertFalse(role.can(self.change, WEDDING_ZONE, records(name, types=(kind,))), (name, kind))

    def test_no_deploy_creates_or_deletes_a_zone(self):
        for role in (self.staging, self.production):
            for action in ("route53:DeleteHostedZone", "route53:CreateHostedZone"):
                self.assertFalse(role.can(action, WEDDING_ZONE), action)

    def test_staging_requests_certificates_in_us_east_1_tagged_staging(self):
        us = {"aws:RequestedRegion": "us-east-1"}
        s = self.staging
        self.assertTrue(s.can("acm:RequestCertificate", "*", {**us, "aws:RequestTag/wedding-env": "staging"}))
        self.assertTrue(s.can("acm:DescribeCertificate", "arn:aws:acm:us-east-1:111122223333:certificate/c",
                              {**us, **tagged("staging")}))
        self.assertFalse(s.can("acm:RequestCertificate", "*", {**us, "aws:RequestTag/wedding-env": "production"}))
        self.assertFalse(s.can("acm:DeleteCertificate", "arn:aws:acm:us-east-1:111122223333:certificate/p",
                               {**us, **tagged("production")}))
        self.assertFalse(s.can("acm:RequestCertificate", "*",
                               {"aws:RequestedRegion": "eu-west-1", "aws:RequestTag/wedding-env": "staging"}))

    def test_staging_certificate_request_may_describe_keys_in_us_east_1_and_mumbai_only(self):
        """Deploy to staging run 50864022434: RequestCertificate in us-east-1 calls kms:DescribeKey on
        AWS's own aws/acm key. ReadOnlyAccess allows the read; the Mumbai lock denied it outside Mumbai.
        The lock now lets this one read action through in us-east-1 (as it does for certificates), nothing else."""
        key = f"arn:aws:kms:us-east-1:{ACCOUNT_ID}:key/150c47a1"
        us = {"aws:RequestedRegion": "us-east-1"}
        self.assertTrue(self.staging.can("kms:DescribeKey", key, us))
        self.assertTrue(self.staging.can("kms:DescribeKey", arn("kms", "key/abc")))
        # No other key action leaves Mumbai, and no region but the two is reachable.
        for action in ("kms:Decrypt", "kms:Encrypt", "kms:CreateGrant", "kms:ScheduleKeyDeletion", "kms:PutKeyPolicy"):
            self.assertFalse(self.staging.can(action, key, us), action)
        eu = {"aws:RequestedRegion": "eu-west-1"}
        self.assertFalse(self.staging.can("kms:DescribeKey", key.replace("us-east-1", "eu-west-1"), eu))
        # Every role keeps the same lock: the production deploy and the plan role follow the same two regions.
        for role in (self.production, self.plan):
            self.assertTrue(role.can("kms:DescribeKey", key, us))
            self.assertFalse(role.can("kms:DescribeKey", key.replace("us-east-1", "eu-west-1"), eu))
            self.assertFalse(role.can("kms:Decrypt", key, us))

    def test_staging_certificate_request_may_grant_acm_use_of_its_key_in_us_east_1_only(self):
        """Deploy to staging run 50872958511: RequestCertificate then asks kms:CreateGrant on the aws/acm key,
        so ACM can use it for the certificate. Only for an AWS service, only through ACM, only in us-east-1."""
        s = self.staging
        key = f"arn:aws:kms:us-east-1:{ACCOUNT_ID}:key/150c47a1"
        via_acm = {"aws:RequestedRegion": "us-east-1", "kms:ViaService": "acm.us-east-1.amazonaws.com",
                   "kms:GrantIsForAWSResource": "true"}
        self.assertTrue(s.can("kms:CreateGrant", key, via_acm))
        # A person's own grant, a call that is not through ACM, or any other service is refused.
        self.assertFalse(s.can("kms:CreateGrant", key, {**via_acm, "kms:GrantIsForAWSResource": "false"}))
        self.assertFalse(s.can("kms:CreateGrant", key, {k: v for k, v in via_acm.items() if k != "kms:GrantIsForAWSResource"}))
        self.assertFalse(s.can("kms:CreateGrant", key, {k: v for k, v in via_acm.items() if k != "kms:ViaService"}))
        self.assertFalse(s.can("kms:CreateGrant", key, {**via_acm, "kms:ViaService": "s3.us-east-1.amazonaws.com"}))
        # Not in another region, and not on an untagged key in Mumbai.
        eu = {**via_acm, "aws:RequestedRegion": "eu-west-1", "kms:ViaService": "acm.eu-west-1.amazonaws.com"}
        self.assertFalse(s.can("kms:CreateGrant", key.replace("us-east-1", "eu-west-1"), eu))
        mumbai = {**via_acm, "aws:RequestedRegion": "ap-south-1", "kms:ViaService": "acm.ap-south-1.amazonaws.com"}
        self.assertFalse(s.can("kms:CreateGrant", arn("kms", "key/untagged"), mumbai))
        # Still nothing else on that key, and the plan role cannot grant at all.
        for action in ("kms:Decrypt", "kms:PutKeyPolicy", "kms:RetireGrant"):
            self.assertFalse(s.can(action, key, via_acm), action)
        self.assertFalse(self.plan.can("kms:CreateGrant", key, via_acm))
        self.assertFalse(s.can("kms:CreateGrant", key, {**via_acm, **tagged("production")}))

    def test_staging_may_save_and_delete_logs_insights_queries(self):
        """The same run: the alarms module's saved queries failed with PutQueryDefinition, whose only
        resource is the empty log-group/log-stream ARN. Allowed by that one ARN, nothing wider."""
        s = self.staging
        queries = f"arn:aws:logs:ap-south-1:{ACCOUNT_ID}:log-group::log-stream:"
        for action in ("logs:PutQueryDefinition", "logs:DeleteQueryDefinition"):
            self.assertTrue(s.can(action, queries), action)
        self.assertFalse(s.can("logs:PutQueryDefinition", queries, {"aws:RequestedRegion": "eu-west-1"}))
        self.assertFalse(s.can("logs:PutQueryDefinition", f"arn:aws:logs:ap-south-1:{ACCOUNT_ID}:log-group:other:*"))
        self.assertFalse(s.can("logs:DeleteLogGroup", queries))
        self.assertFalse(self.plan.can("logs:PutQueryDefinition", queries))
        self.assertFalse(ROOT.role(LOGS_STAGING).can("logs:PutQueryDefinition", queries))

    def test_production_certificates_only_in_us_east_1_or_mumbai(self):
        self.assertTrue(self.production.can("acm:RequestCertificate", "*", {"aws:RequestedRegion": "us-east-1"}))
        self.assertFalse(self.production.can("acm:RequestCertificate", "*", {"aws:RequestedRegion": "eu-west-1"}))

    def test_plan_reads_records_and_certificates_and_changes_nothing(self):
        us = {"aws:RequestedRegion": "us-east-1"}
        self.assertTrue(self.plan.can("route53:ListResourceRecordSets", WEDDING_ZONE))
        self.assertTrue(self.plan.can("acm:DescribeCertificate", "arn:aws:acm:us-east-1:111122223333:certificate/c", us))
        self.assertFalse(self.plan.can(self.change, WEDDING_ZONE, records("staging.thedjwedding.com")))


if __name__ == "__main__":
    unittest.main()


class CloudShellScript(unittest.TestCase):
    """CloudShell's home folder holds only about 1 GB; the AWS provider alone fills it (#65)."""

    script = (pathlib.Path(__file__).resolve().parents[1] / "cloudshell.sh").read_text()

    def test_keeps_provider_plugins_out_of_home(self):
        self.assertRegex(self.script, r'(?m)^export TF_DATA_DIR="\$\{TF_DATA_DIR:-/tmp/')

    def test_installs_tofu_outside_home(self):
        self.assertNotIn('${HOME}/.local/bin', self.script)

    def test_checks_free_space_before_init(self):
        self.assertIn("df ", self.script)
        self.assertLess(self.script.index("df "), self.script.index("tofu init"))


class PolicyDocumentsAwsAccepts(unittest.TestCase):
    """IAM rejects a policy whose resource ARN has a wildcard service ("vendor"), e.g.
    arn:aws:*:… ("Resource vendor must be fully qualified and cannot contain regexes").
    The offline model accepted it; the first real apply did not (#65)."""

    def test_every_arn_names_its_service(self):
        bad = []
        for tf in sorted((pathlib.Path(__file__).resolve().parents[1]).glob("*.tf")):
            for n, line in enumerate(tf.read_text().splitlines(), 1):
                for service in re.findall(r'arn:aws:([^:"]*):', line):
                    if not re.fullmatch(r"[a-z0-9-]+", service):
                        bad.append(f"{tf.name}:{n}: {line.strip()}")
        self.assertEqual(bad, [])
