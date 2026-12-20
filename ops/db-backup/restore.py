"""Restore a database backup, or rehearse one (Spec 0.3, #123; ADR-013, ADR-017).

The escape hatch made one command. Standard library and boto3 only (no API package), so it
runs in AWS CloudShell as it is. psql does the restoring; the target database is named by
the environment variable TARGET_DATABASE_URL, never an argument, so it stays out of shell
history, and it never appears in the output.

    python3 restore.py list    --environment production [--bucket B] [--limit 24]
    python3 restore.py restore --environment production [--key KEY] [--bucket B]
    python3 restore.py drill   --environment production [--key KEY] [--bucket B]
    python3 restore.py needs   --environment production [--key KEY] [--bucket B]

    restore, drill: [--download-dir DIR] [--report-json FILE]

`list` shows the recent backups, newest first, with their time and size. `restore` and
`drill` take the backup `latest.json` names (or --key), and in this order:

1. download it into a private temporary directory (deleted afterwards, whatever happens);
2. check its SHA-256 against the one recorded with it;
3. check the target PostgreSQL's major version is at least the one the dump was made by
   and for (the message names the version needed);
4. check the target's schema `public` has no tables;
5. restore it with psql in one transaction, stopping at the first error, so a failed
   restore leaves `public` empty;
6. print a report: counts and table names only, as JSON and as a Markdown block to paste
   (ADR-021): mode, Environment, backup time and size, how long it took, schema revision,
   Environment Marker, tables, rows per table, Households.

`drill` is the Restore Drill: the same, run by `drill.sh` against a throw-away PostgreSQL in
CloudShell, and its report says so. `needs` prints the PostgreSQL major a backup needs
(drill.sh installs it). Run `restore` as the migrator role on a new, empty database.

Exit codes: 0 done; 2 usage (e.g. no TARGET_DATABASE_URL); 3 refused before anything was
restored; 4 the restore failed (and was rolled back).
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zlib
from urllib.parse import parse_qsl, unquote, urlsplit

import boto3
from botocore.exceptions import BotoCoreError, ClientError

USAGE = 2
REFUSED = 3
FAILED = 4

REGION = "ap-south-1"
PREFIX = "db-backups/"
TARGET_VARIABLE = "TARGET_DATABASE_URL"
HEADER_BYTES = 65536
STAMP = re.compile(r"backup-(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z")
DUMPED = re.compile(r"^-- Dumped (?:from database|by pg_dump) version (\d+)", re.M)
NO_HOUSEHOLDS = "no Households table yet"


class Refused(Exception):
    """Stopped before anything was restored."""


class Failed(Exception):
    """The restore itself failed (and was rolled back)."""


# --- The target database, through psql ----------------------------------------------

_LIBPQ = {
    "host": "PGHOST", "port": "PGPORT", "user": "PGUSER", "password": "PGPASSWORD", "dbname": "PGDATABASE",
    "sslmode": "PGSSLMODE", "sslrootcert": "PGSSLROOTCERT", "connect_timeout": "PGCONNECT_TIMEOUT",
    "application_name": "PGAPPNAME",
}


def _pg_env(url: str) -> dict:
    """libpq's environment for a postgresql:// URL, so neither it nor its password is ever
    on a command line."""
    parts = urlsplit(url)
    if parts.scheme not in ("postgres", "postgresql"):
        raise Refused(f"{TARGET_VARIABLE} must be a postgresql:// URL")
    env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
    for key, value in (
        ("PGUSER", parts.username), ("PGPASSWORD", parts.password), ("PGHOST", parts.hostname),
        ("PGPORT", str(parts.port) if parts.port else None), ("PGDATABASE", parts.path.lstrip("/")),
    ):
        if value:
            env[key] = unquote(value)
    for key, value in parse_qsl(parts.query):
        if key in _LIBPQ:
            env[_LIBPQ[key]] = value
    env.setdefault("PGCONNECT_TIMEOUT", "15")
    return env


class Target:
    def __init__(self, url: str):
        self._url = url
        self._env = _pg_env(url)
        password = urlsplit(url).password
        self._secrets = [s for s in (url, password, unquote(password) if password else None) if s]

    def scrub(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "<hidden>")
        return text

    def query(self, sql: str) -> str:
        result = subprocess.run(
            ["psql", "-X", "-A", "-t", "-q", "-v", "ON_ERROR_STOP=1", "-c", sql],
            env=self._env, capture_output=True, text=True,
        )
        if result.returncode != 0:
            raise Refused(f"can't reach the target database: {self.scrub(result.stderr.strip())[-500:]}")
        return result.stdout.strip()

    def restore(self, dump: str) -> None:
        """Feed the gzipped dump to psql in one transaction, stopping at the first error."""
        proc = subprocess.Popen(
            ["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "--single-transaction", "-f", "-"],
            env=self._env, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
        assert proc.stdin is not None
        try:
            with gzip.open(dump, "rb") as source:
                shutil.copyfileobj(source, proc.stdin, 1 << 20)
        except BrokenPipeError:
            pass  # psql stopped at an error; its message says which
        finally:
            try:
                proc.stdin.close()
            except BrokenPipeError:
                pass
        stderr = proc.stderr.read().decode(errors="replace") if proc.stderr else ""
        if proc.wait() != 0:
            raise Failed(f"the restore failed and was rolled back: {self.scrub(stderr.strip())[-1500:]}")


# --- The backups, in S3 -------------------------------------------------------------


def _s3():
    return boto3.client("s3", region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or REGION)


def find_bucket(s3, environment: str, given: str | None) -> str:
    if given:
        return given
    names = [b["Name"] for b in s3.list_buckets().get("Buckets", []) if b["Name"].startswith(f"wedding-{environment}-backups-")]
    if len(names) != 1:
        found = "none" if not names else ", ".join(names)
        raise Refused(f"expected one bucket wedding-{environment}-backups-<account id>, found {found}: pass --bucket")
    return names[0]


def taken_at(key: str) -> str | None:
    match = STAMP.search(key)
    if not match:
        return None
    y, mo, d, h, mi, s = match.groups()
    return f"{y}-{mo}-{d}T{h}:{mi}:{s}Z"


def backups(s3, bucket: str) -> list[dict]:
    """Every backup under the prefix, newest first."""
    found, token = [], None
    while True:
        page = s3.list_objects_v2(Bucket=bucket, Prefix=PREFIX, **({"ContinuationToken": token} if token else {}))
        for item in page.get("Contents", []):
            if item["Key"].endswith(".sql.gz"):
                found.append({"key": item["Key"], "bytes": item["Size"], "taken_at": taken_at(item["Key"]) or ""})
        if not page.get("IsTruncated"):
            break
        token = page["NextContinuationToken"]
    return sorted(found, key=lambda b: (b["taken_at"], b["key"]), reverse=True)


def chosen_key(s3, bucket: str, key: str | None) -> str:
    if key:
        return key
    try:
        latest = json.loads(s3.get_object(Bucket=bucket, Key=f"{PREFIX}latest.json")["Body"].read())
    except ClientError:
        raise Refused(f"no {PREFIX}latest.json in {bucket}: has a backup ever run? (or pass --key)") from None
    return latest["key"]


def _head(s3, bucket: str, key: str) -> dict:
    try:
        return s3.head_object(Bucket=bucket, Key=key)
    except ClientError:
        raise Refused(f"no backup {key} in {bucket} (`list` shows what there is)") from None


def needed_major(header: str) -> int | None:
    """The PostgreSQL major a plain dump needs: the newer of the server it was dumped from
    and the pg_dump that wrote it (a newer pg_dump writes settings older servers refuse)."""
    majors = [int(m) for m in DUMPED.findall(header)]
    return max(majors) if majors else None


def _header_of(path: str) -> str:
    with gzip.open(path, "rt", errors="replace") as dump:
        return dump.read(HEADER_BYTES)


def _sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for chunk in iter(lambda: file.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


# --- The report: catalogue queries and count(*) only ----------------------------------


def _ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def report(target: Target, *, mode: str, environment: str, key: str, size: int, seconds: float,
           dump_major: int | None, target_major: int) -> dict:
    names = [n for n in target.query(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename").splitlines() if n]
    rows = {name: int(target.query(f"SELECT count(*) FROM public.{_ident(name)}")) for name in names}
    revision = target.query("SELECT version_num FROM public.alembic_version") if "alembic_version" in rows else ""
    marker = target.query("SELECT environment FROM public.environment_marker") if "environment_marker" in rows else ""
    return {
        "mode": mode,
        "environment": environment,
        "backup_key": key,
        "backup_taken_at": taken_at(key),
        "backup_bytes": size,
        "duration_seconds": round(seconds, 1),
        "dump_postgres_major": dump_major,
        "target_postgres_major": target_major,
        "schema_revision": revision or None,
        "environment_marker": marker or None,
        "tables": len(rows),
        "rows_per_table": rows,
        "households": rows.get("households", NO_HOUSEHOLDS),
    }


def markdown(data: dict) -> str:
    title = "Restore Drill report" if data["mode"] == "drill" else "Restore report"
    lines = [
        f"## {title}",
        "",
        "| | |",
        "| :-- | :-- |",
        f"| Mode | {data['mode']} |",
        f"| Backup from | {data['environment']} |",
        f"| Backup | `{data['backup_key']}` |",
        f"| Taken at | {data['backup_taken_at'] or 'unknown'} |",
        f"| Size | {data['backup_bytes']} bytes |",
        f"| Restore took | {data['duration_seconds']} s |",
        f"| PostgreSQL | dump {data['dump_postgres_major']}, target {data['target_postgres_major']} |",
        f"| Schema revision | {data['schema_revision'] or 'none'} |",
        f"| Environment Marker | {data['environment_marker'] or 'none'} |",
        f"| Households | {data['households']} |",
        f"| Tables | {data['tables']} |",
        "",
        "| Table | Rows |",
        "| :-- | --: |",
        *[f"| `{name}` | {count} |" for name, count in data["rows_per_table"].items()],
    ]
    return "\n".join(lines) + "\n"


# --- Commands -------------------------------------------------------------------------


def do_list(args) -> int:
    s3 = _s3()
    bucket = find_bucket(s3, args.environment, args.bucket)
    found = backups(s3, bucket)[: args.limit]
    print(f"Backups in s3://{bucket}/{PREFIX} (newest first):")
    for b in found:
        print(f"{b['taken_at'] or '(no time)':<22} {b['bytes']:>12} bytes  {b['key']}")
    if not found:
        print("(none)")
    return 0


def do_needs(args) -> int:
    s3 = _s3()
    bucket = find_bucket(s3, args.environment, args.bucket)
    key = chosen_key(s3, bucket, args.key)
    _head(s3, bucket, key)
    body = s3.get_object(Bucket=bucket, Key=key, Range=f"bytes=0-{HEADER_BYTES - 1}")["Body"].read()
    header = zlib.decompressobj(31).decompress(body).decode(errors="replace")
    major = needed_major(header)
    if major is None:
        raise Refused(f"{key} has no pg_dump header: is it a backup?")
    print(major)
    return 0


def do_restore(args, mode: str) -> int:
    url = os.environ.get(TARGET_VARIABLE)
    if not url:
        print(f"restore: set {TARGET_VARIABLE} to the new, empty database's URL (never pass it as an argument)",
              file=sys.stderr)
        return USAGE
    target = Target(url)
    s3 = _s3()
    bucket = find_bucket(s3, args.environment, args.bucket)
    key = chosen_key(s3, bucket, args.key)
    head = _head(s3, bucket, key)
    expected = (head.get("Metadata") or {}).get("sha256")
    if not expected:
        raise Refused(f"{key} has no SHA-256 recorded with it: refusing to restore what can't be checked")

    if args.download_dir:
        os.makedirs(args.download_dir, exist_ok=True)
    workdir = tempfile.mkdtemp(prefix="restore-", dir=args.download_dir)  # private: mode 0700
    try:
        path = os.path.join(workdir, "backup.sql.gz")
        print(f"downloading s3://{bucket}/{key} ({head['ContentLength']} bytes)", file=sys.stderr)
        s3.download_file(bucket, key, path)
        if _sha256(path) != expected:
            raise Refused(f"{key}: its SHA-256 doesn't match the one recorded with it (damaged or changed): not restored")
        dump_major = needed_major(_header_of(path))
        target_major = int(target.query("SHOW server_version_num")) // 10000
        if dump_major is not None and target_major < dump_major:
            raise Refused(
                f"the target runs PostgreSQL {target_major}; this backup needs PostgreSQL {dump_major} or newer "
                "(make the new database with that version)"
            )
        existing = int(target.query("SELECT count(*) FROM pg_tables WHERE schemaname = 'public'"))
        if existing:
            raise Refused(
                f"the target is not empty: schema public has {existing} table{'s' if existing != 1 else ''}. "
                "A restore only goes into a new, empty database, never over a live one"
            )
        print("restoring in one transaction ...", file=sys.stderr)
        started = time.monotonic()
        target.restore(path)
        seconds = time.monotonic() - started
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    data = report(target, mode=mode, environment=args.environment, key=key, size=head["ContentLength"],
                  seconds=seconds, dump_major=dump_major, target_major=target_major)
    if args.report_json:
        with open(args.report_json, "w") as file:
            json.dump(data, file, indent=2)
    print(json.dumps(data, indent=2))
    print()
    print("Paste this on the drill ticket:" if mode == "drill" else "The report (counts only, safe to paste):")
    print()
    print(markdown(data), end="")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="restore.py", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("list", "recent backups, newest first"),
        ("restore", "restore into the new, empty database at $TARGET_DATABASE_URL"),
        ("drill", "the Restore Drill (drill.sh runs it against a throw-away PostgreSQL)"),
        ("needs", "the PostgreSQL major a backup needs"),
    ):
        sub = commands.add_parser(name, help=help_text)
        sub.add_argument("--environment", required=True, choices=["staging", "production"])
        sub.add_argument("--bucket", help="default: the one bucket named wedding-<environment>-backups-*")
        if name == "list":
            sub.add_argument("--limit", type=int, default=24)
        else:
            sub.add_argument("--key", help="a backup's key (default: the one latest.json names)")
        if name in ("restore", "drill"):
            sub.add_argument("--download-dir", help="where the private temporary directory goes (default: the system's)")
            sub.add_argument("--report-json", help="also write the report's JSON here")
    args = parser.parse_args(argv)

    try:
        if args.command == "list":
            return do_list(args)
        if args.command == "needs":
            return do_needs(args)
        return do_restore(args, args.command)
    except Refused as refusal:
        print(f"refused, nothing restored: {refusal}", file=sys.stderr)
        return REFUSED
    except Failed as failure:
        print(f"FAILED: {failure}", file=sys.stderr)
        return FAILED
    except (ClientError, BotoCoreError) as error:
        print(f"refused, nothing restored: AWS said: {error}", file=sys.stderr)
        return REFUSED


if __name__ == "__main__":
    sys.exit(main())
