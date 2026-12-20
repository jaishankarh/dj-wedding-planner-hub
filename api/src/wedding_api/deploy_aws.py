"""The deploy runner's AWS adapter: S3, CloudFront, ECR and Lambda through boto3 (Spec 0.1),
and the CloudWatch Logs client wedding-read-logs uses (#159).

Deploy tooling only, never imported by the app. It uses the deploy workflow's own
OIDC role in ap-south-1 and implements deploy_runner's `Cloud` protocol; tests use
deploy_runner.FakeCloud, and this module under moto and botocore's Stubber.
It reads no database credential: the ops function is the only thing that touches
the database (ADR-020).
"""

from __future__ import annotations

import base64
import json
import time

import boto3
from botocore.config import Config

REGION = "ap-south-1"
# The ops function may run for up to 300 seconds (infra/modules/app), the backup function
# for up to 600 (infra/modules/backup).
INVOKE_READ_TIMEOUT = 630
WAIT_ATTEMPTS = 120


def logs_client(region: str = REGION):
    """CloudWatch Logs for wedding-read-logs (the Read logs workflow's read-only role, #159)."""
    return boto3.client("logs", region_name=region)


class Boto3Cloud:
    def __init__(self, region: str = REGION):
        self._s3 = boto3.client("s3", region_name=region)
        self._cloudfront = boto3.client("cloudfront", region_name=region)
        self._ecr = boto3.client("ecr", region_name=region)
        self._lambda = boto3.client(
            "lambda", region_name=region, config=Config(read_timeout=INVOKE_READ_TIMEOUT, retries={"max_attempts": 0})
        )
        self._wait_delay = 5.0

    # --- web -------------------------------------------------------------------------

    def put_object(self, bucket, key, body, content_type, cache_control):
        self._s3.put_object(Bucket=bucket, Key=key, Body=body, ContentType=content_type, CacheControl=cache_control)

    def invalidate(self, distribution_id, paths, reference):
        self._cloudfront.create_invalidation(
            DistributionId=distribution_id,
            InvalidationBatch={"Paths": {"Quantity": len(paths), "Items": list(paths)}, "CallerReference": reference},
        )

    # --- registry --------------------------------------------------------------------

    def registry_uri(self, repository):
        try:
            [found] = self._ecr.describe_repositories(repositoryNames=[repository])["repositories"]
        except self._ecr.exceptions.RepositoryNotFoundException:
            return None
        return found["repositoryUri"]

    def image_exists(self, repository, tag):
        try:
            self._ecr.describe_images(repositoryName=repository, imageIds=[{"imageTag": tag}])
        except self._ecr.exceptions.ImageNotFoundException:
            return False
        return True

    def registry_credentials(self):
        data = self._ecr.get_authorization_token()["authorizationData"][0]
        username, password = base64.b64decode(data["authorizationToken"]).decode().split(":", 1)
        return username, password, data["proxyEndpoint"]

    # --- functions -------------------------------------------------------------------

    def set_function_image(self, function, image_uri, release):
        """Point the function at the image and set RELEASE, keeping its other variables."""
        self._lambda.update_function_code(FunctionName=function, ImageUri=image_uri, Publish=False)
        self._wait(function)
        current = self._lambda.get_function_configuration(FunctionName=function)
        variables = dict((current.get("Environment") or {}).get("Variables") or {})
        variables["RELEASE"] = release
        self._lambda.update_function_configuration(FunctionName=function, Environment={"Variables": variables})
        self._wait(function)

    def _wait(self, function):
        for _ in range(WAIT_ATTEMPTS):
            config = self._lambda.get_function_configuration(FunctionName=function)
            status = config.get("LastUpdateStatus")
            if status == "Successful":
                return
            if status == "Failed":
                reason = config.get("LastUpdateStatusReason") or "no reason given"
                raise RuntimeError(f"updating {function} failed: {reason}")
            time.sleep(self._wait_delay)
        raise RuntimeError(f"updating {function} did not finish in time")

    def invoke(self, function, payload):
        """(FunctionError or None, the payload as text)."""
        response = self._lambda.invoke(FunctionName=function, Payload=json.dumps(payload).encode())
        return response.get("FunctionError"), response["Payload"].read().decode("utf-8", "replace")
