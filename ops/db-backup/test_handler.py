"""Round-trip test: dump a real PostgreSQL into a mocked S3, restore it elsewhere.

Needs a local PostgreSQL and pg_dump/psql on PATH:
    TEST_PG_URL=postgresql://postgres:pw@localhost/postgres python -m pytest ops/db-backup
"""

import gzip
import json
import os
import subprocess
import uuid

import boto3
import pytest
from moto import mock_aws

import handler

BASE_URL = os.environ.get("TEST_PG_URL", "postgresql://postgres:pw@localhost/postgres")


def _psql(url, sql):
    return subprocess.run(["psql", url, "-v", "ON_ERROR_STOP=1", "-Atc", sql],
                          check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def databases():
    src, dst = f"src_{uuid.uuid4().hex[:8]}", f"dst_{uuid.uuid4().hex[:8]}"
    for name in (src, dst):
        _psql(BASE_URL, f"CREATE DATABASE {name}")
    root = BASE_URL.rsplit("/", 1)[0]
    yield f"{root}/{src}", f"{root}/{dst}"
    for name in (src, dst):
        _psql(BASE_URL, f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")


@mock_aws
def test_backup_round_trip(databases, monkeypatch):
    src, dst = databases
    _psql(src, "CREATE SCHEMA auth; CREATE TABLE auth.users(id int);"  # Supabase-style schema, must be skipped
               "CREATE TABLE household(id serial primary key, name text not null);"
               "INSERT INTO household(name) VALUES ('Sharma'), ('Joshi');")

    s3 = boto3.client("s3", region_name="ap-south-1")
    s3.create_bucket(Bucket="backups", CreateBucketConfiguration={"LocationConstraint": "ap-south-1"})
    ssm = boto3.client("ssm", region_name="ap-south-1")
    ssm.put_parameter(Name="/wedding/staging/backup/database-url", Value=src, Type="SecureString")

    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
    monkeypatch.setenv("BACKUP_BUCKET", "backups")
    monkeypatch.setenv("DATABASE_URL_PARAM", "/wedding/staging/backup/database-url")
    monkeypatch.delenv("DATABASE_URL", raising=False)

    summary = handler.handler()

    latest = json.loads(s3.get_object(Bucket="backups", Key="db-backups/latest.json")["Body"].read())
    assert latest["key"] == summary["key"]
    body = gzip.decompress(s3.get_object(Bucket="backups", Key=summary["key"])["Body"].read()).decode()
    assert '"auth"' not in body
    assert "pw@" not in body

    subprocess.run(["psql", dst, "-v", "ON_ERROR_STOP=1", "-q"], input=body, text=True, check=True)
    assert _psql(dst, "SELECT string_agg(name, ',' ORDER BY id) FROM household") == "Sharma,Joshi"
    assert _psql(dst, "SELECT count(*) FROM information_schema.schemata WHERE schema_name='auth'") == "0"


@mock_aws
def test_failed_dump_raises_without_leaking_url(monkeypatch):
    s3 = boto3.client("s3", region_name="ap-south-1")
    s3.create_bucket(Bucket="backups", CreateBucketConfiguration={"LocationConstraint": "ap-south-1"})
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
    monkeypatch.setenv("BACKUP_BUCKET", "backups")
    monkeypatch.delenv("DATABASE_URL_PARAM", raising=False)
    bad = "postgresql://postgres:secret@localhost/does_not_exist"
    monkeypatch.setenv("DATABASE_URL", bad)

    with pytest.raises(RuntimeError) as exc:
        handler.handler()
    assert "secret" not in str(exc.value)
    assert "Contents" not in s3.list_objects_v2(Bucket="backups")
