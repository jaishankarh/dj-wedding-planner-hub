"""Test stand-in for `python3 restore.py` under drill.sh (Spec 0.3, #123).

drill.sh runs the restore tool as a separate process, so moto's in-process S3 can't be shared
with the test. This shim starts moto, fills the bucket from SHIM_OBJECTS (a JSON list of
{"key", "file", "sha256"} the test wrote), optionally sleeps (SHIM_SLEEP, to be interrupted)
and then runs the real restore.main with drill.sh's arguments. Tests only.
"""

import json
import os
import sys
import time
from pathlib import Path

import boto3
from moto import mock_aws

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import restore  # noqa: E402

BUCKET = "wedding-staging-backups-111122223333"


def main() -> int:
    with mock_aws():
        s3 = boto3.client("s3", region_name="ap-south-1")
        s3.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "ap-south-1"})
        for obj in json.loads(Path(os.environ["SHIM_OBJECTS"]).read_text()):
            body = Path(obj["file"]).read_bytes()
            s3.put_object(Bucket=BUCKET, Key=obj["key"], Body=body, Metadata={"sha256": obj["sha256"]})
            s3.put_object(Bucket=BUCKET, Key="db-backups/latest.json", Body=json.dumps({"key": obj["key"]}).encode())
        if os.environ.get("SHIM_SLEEP"):
            Path(os.environ["SHIM_STARTED"]).write_text("started")
            time.sleep(float(os.environ["SHIM_SLEEP"]))
        return restore.main(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
