"""Scheduled full SQL backup of the wedding database to S3 (ADR-013).

Runs `pg_dump` against the database, gzips the plain-SQL output and uploads it
to a private S3 bucket in Mumbai. Plain SQL, without owners or privileges, so a
backup restores into *any* PostgreSQL (Supabase, RDS, Cloud SQL, a laptop):

    gunzip -c backup.sql.gz | psql "$TARGET_DATABASE_URL"

Configuration (environment variables):

    BACKUP_BUCKET            required  S3 bucket name
    BACKUP_PREFIX            optional  key prefix, default "db-backups/"
    BACKUP_SCHEMAS           optional  comma-separated schemas, default "public"
                                       (Supabase's own schemas such as auth and
                                       storage are left out: they don't restore
                                       into plain PostgreSQL and the app doesn't
                                       use them)
    DATABASE_URL_PARAM       one of    SSM SecureString parameter holding the URL
    DATABASE_URL             one of    the URL itself (local runs and tests only)
    PG_DUMP_PATH             optional  default "pg_dump"
    PG_DUMP_TIMEOUT_SECONDS  optional  default 600

The schedule (hourly), retention and lock period live in the OpenTofu backup module
(infra/modules/backup), not here.
A failed dump raises, so the Lambda reports an error and the alarm fires.
"""

from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import tempfile

import boto3

FOOTER = b"-- PostgreSQL database dump complete"


def _config() -> dict:
    prefix = os.environ.get("BACKUP_PREFIX", "db-backups/").strip("/")
    return {
        "bucket": os.environ["BACKUP_BUCKET"],
        "prefix": f"{prefix}/" if prefix else "",
        "schemas": [s.strip() for s in os.environ.get("BACKUP_SCHEMAS", "public").split(",") if s.strip()],
        "url_param": os.environ.get("DATABASE_URL_PARAM"),
        "url": os.environ.get("DATABASE_URL"),
        "pg_dump": os.environ.get("PG_DUMP_PATH", "pg_dump"),
        "timeout": int(os.environ.get("PG_DUMP_TIMEOUT_SECONDS", "600")),
    }


def _database_url(cfg: dict) -> str:
    if cfg["url_param"]:
        ssm = boto3.client("ssm")
        return ssm.get_parameter(Name=cfg["url_param"], WithDecryption=True)["Parameter"]["Value"]
    if cfg["url"]:
        return cfg["url"]
    raise RuntimeError("Set DATABASE_URL_PARAM (or DATABASE_URL for local runs)")


def _dump(cfg: dict, url: str, out_path: str) -> None:
    """Stream pg_dump through gzip into out_path. Never logs the URL."""
    cmd = [cfg["pg_dump"], "--format=plain", "--no-owner", "--no-privileges", "--quote-all-identifiers"]
    cmd += [f"--schema={s}" for s in cfg["schemas"]]
    cmd += ["--dbname", url]
    with tempfile.TemporaryFile() as err, gzip.open(out_path, "wb") as gz:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err)
        tail = b""
        assert proc.stdout is not None
        for line in proc.stdout:
            # A dumped schema such as "public" already exists in any fresh database.
            if line.startswith(b"CREATE SCHEMA ") and b"IF NOT EXISTS" not in line:
                line = b"CREATE SCHEMA IF NOT EXISTS " + line[len(b"CREATE SCHEMA "):]
            gz.write(line)
            tail = (tail + line)[-4096:]
        try:
            code = proc.wait(timeout=cfg["timeout"])
        except subprocess.TimeoutExpired:
            proc.kill()
            raise RuntimeError(f"pg_dump timed out after {cfg['timeout']}s")
        err.seek(0)
        stderr = err.read().decode(errors="replace").replace(url, "<DATABASE_URL>")
    if code != 0:
        raise RuntimeError(f"pg_dump failed with exit code {code}: {stderr[-2000:]}")
    if FOOTER not in tail:
        raise RuntimeError("pg_dump output is incomplete (no completion footer)")


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def handler(event=None, context=None) -> dict:
    cfg = _config()
    url = _database_url(cfg)
    now = dt.datetime.now(dt.timezone.utc)
    key = f"{cfg['prefix']}{now:%Y/%m/%d}/backup-{now:%Y%m%dT%H%M%SZ}.sql.gz"

    workdir = tempfile.mkdtemp(dir="/tmp" if os.path.isdir("/tmp") else None)
    try:
        path = os.path.join(workdir, "backup.sql.gz")
        _dump(cfg, url, path)
        size = os.path.getsize(path)
        digest = _sha256(path)

        s3 = boto3.client("s3")
        s3.upload_file(
            path, cfg["bucket"], key,
            ExtraArgs={
                "ContentType": "application/sql",
                "ContentEncoding": "gzip",
                "ServerSideEncryption": "AES256",
                "Metadata": {"sha256": digest, "schemas": ",".join(cfg["schemas"])},
            },
        )
        summary = {"key": key, "bytes": size, "sha256": digest, "taken_at": now.isoformat()}
        s3.put_object(
            Bucket=cfg["bucket"], Key=f"{cfg['prefix']}latest.json",
            Body=json.dumps(summary).encode(), ContentType="application/json",
            ServerSideEncryption="AES256",
        )
        print(json.dumps({"backup": "ok", **summary}))
        return summary
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":  # local run: DATABASE_URL=... BACKUP_BUCKET=... python handler.py
    handler()
