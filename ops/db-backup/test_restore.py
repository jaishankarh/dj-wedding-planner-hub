"""The restore tool (Spec 0.3, #123): list, restore and drill, against real PostgreSQL 16.

The seed database (`wedding-ops migrate` + `seed`) is backed up through the real handler
into a mocked S3, then restored with the tool into a second, empty database.

    TEST_PG_URL=postgresql://postgres@127.0.0.1:54316/postgres uv run --project api pytest ops/db-backup
"""

import gzip
import hashlib
import json
import os
import subprocess
import sys
import uuid

import boto3
import pytest
from moto import mock_aws

import handler
import restore

BASE_URL = os.environ.get("TEST_PG_URL", "postgresql://postgres:pw@localhost/postgres")
BUCKET = "wedding-staging-backups-111122223333"
PREFIX = "db-backups/"


def psql(url, sql):
    return subprocess.run(["psql", url, "-v", "ON_ERROR_STOP=1", "-Atc", sql],
                          check=True, capture_output=True, text=True).stdout.strip()


def with_password(url, password="s3cretpw"):
    scheme, rest = url.split("://", 1)
    user, host = rest.split("@", 1)
    return f"{scheme}://{user.split(':')[0]}:{password}@{host}"


@pytest.fixture
def new_database():
    made = []

    def make():
        name = f"r_{uuid.uuid4().hex[:10]}"
        psql(BASE_URL, f"CREATE DATABASE {name}")
        made.append(name)
        return f"{BASE_URL.rsplit('/', 1)[0]}/{name}"

    yield make
    for name in made:
        psql(BASE_URL, f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")


@pytest.fixture(scope="module")
def seeded():
    """A migrated and seeded dev database, made once: the source of every backup here."""
    name = f"seed_{uuid.uuid4().hex[:10]}"
    psql(BASE_URL, f"CREATE DATABASE {name}")
    url = f"{BASE_URL.rsplit('/', 1)[0]}/{name}"
    env = {**os.environ, "APP_ENV": "dev", "DATABASE_URL": url, "MIGRATOR_DATABASE_URL": url}
    for command in ("migrate", "seed"):
        subprocess.run([sys.executable, "-m", "wedding_api.ops", command], env=env, check=True, capture_output=True)
    yield url
    psql(BASE_URL, f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")


@pytest.fixture
def s3(monkeypatch):
    with mock_aws():
        monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
        client = boto3.client("s3", region_name="ap-south-1")
        client.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "ap-south-1"})
        client.create_bucket(Bucket="wedding-production-backups-111122223333",
                             CreateBucketConfiguration={"LocationConstraint": "ap-south-1"})
        yield client


def back_up(url, monkeypatch, capsys=None):
    monkeypatch.setenv("BACKUP_BUCKET", BUCKET)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.delenv("DATABASE_URL_PARAM", raising=False)
    return handler.handler()


def put_dump(s3, text, key=f"{PREFIX}2027/01/10/backup-20270110T093000Z.sql.gz", sha256=None, latest=True):
    body = gzip.compress(text.encode())
    digest = sha256 or hashlib.sha256(body).hexdigest()
    s3.put_object(Bucket=BUCKET, Key=key, Body=body, Metadata={"sha256": digest, "schemas": "public"})
    if latest:
        s3.put_object(Bucket=BUCKET, Key=f"{PREFIX}latest.json",
                      Body=json.dumps({"key": key, "bytes": len(body), "sha256": digest, "taken_at": "x"}).encode())
    return key


def dump_text(s3, key):
    return gzip.decompress(s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()).decode()


def tables(url):
    return int(psql(url, "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'"))


def run(capsys, monkeypatch, argv, target=None, tmp_path=None):
    if target is None:
        monkeypatch.delenv("TARGET_DATABASE_URL", raising=False)
    else:
        monkeypatch.setenv("TARGET_DATABASE_URL", target)
    report_file = None
    if tmp_path is not None:
        report_file = tmp_path / "report.json"
        argv = [*argv, "--report-json", str(report_file)]
    code = restore.main(argv)
    out = capsys.readouterr()
    report = json.loads(report_file.read_text()) if report_file is not None and report_file.exists() else None
    return code, out.out, out.err, report


def source_counts(url):
    names = psql(url, "SELECT string_agg(tablename, ',' ORDER BY tablename) FROM pg_tables WHERE schemaname='public'")
    return {name: int(psql(url, f'SELECT count(*) FROM public."{name}"')) for name in names.split(",")}


# --- The round trip -----------------------------------------------------------------


def test_a_drill_restores_the_seed_backup_and_reports_counts_that_match(s3, seeded, new_database, monkeypatch, capsys, tmp_path):
    summary = back_up(seeded, monkeypatch)
    capsys.readouterr()
    target = new_database()

    code, out, err, report = run(capsys, monkeypatch, ["drill", "--environment", "staging"], target, tmp_path)

    assert code == 0, err
    assert report["mode"] == "drill"
    assert report["environment"] == "staging"
    assert report["backup_key"] == summary["key"]
    assert report["backup_bytes"] == summary["bytes"]
    assert report["rows_per_table"] == source_counts(seeded)
    assert report["tables"] == len(source_counts(seeded))
    assert report["schema_revision"] == psql(seeded, "SELECT version_num FROM alembic_version")
    assert report["environment_marker"] == "dev"
    assert report["households"] == source_counts(seeded)["households"]  # the table exists from migration 0014 (Spec 2.1)
    assert isinstance(report["duration_seconds"], (int, float))
    assert report["dump_postgres_major"] >= 16
    assert "## Restore Drill report" in out and "| Table | Rows |" in out
    assert source_counts(target) == source_counts(seeded)


def test_a_real_restore_names_its_mode_and_a_given_backup(s3, seeded, new_database, monkeypatch, capsys, tmp_path):
    first = back_up(seeded, monkeypatch)
    put_dump(s3, "SELECT 1;\n", key=f"{PREFIX}2099/01/01/backup-20990101T000000Z.sql.gz")  # latest.json now points here
    capsys.readouterr()
    target = new_database()

    code, out, err, report = run(capsys, monkeypatch, ["restore", "--environment", "staging", "--key", first["key"]],
                                 target, tmp_path)

    assert code == 0, err
    assert report["mode"] == "restore" and report["backup_key"] == first["key"]
    assert "## Restore report" in out
    assert tables(target) == report["tables"] > 0


def test_households_are_counted_once_the_table_exists(s3, new_database, monkeypatch, capsys, tmp_path):
    source = new_database()
    psql(source, "CREATE TABLE households(id int); INSERT INTO households VALUES (1), (2), (3);")
    back_up(source, monkeypatch)
    capsys.readouterr()

    code, _, err, report = run(capsys, monkeypatch, ["drill", "--environment", "staging"], new_database(), tmp_path)

    assert code == 0, err
    assert report["households"] == 3
    assert report["schema_revision"] is None and report["environment_marker"] is None


# --- Refusals before anything is restored (exit 3) ------------------------------------


def test_a_tampered_backup_is_refused_before_anything_is_restored(s3, seeded, new_database, monkeypatch, capsys, tmp_path):
    summary = back_up(seeded, monkeypatch)
    text = dump_text(s3, summary["key"]).replace("Meera", "Mallory")
    put_dump(s3, text, key=summary["key"], sha256=summary["sha256"])  # content changed, recorded digest kept
    target = new_database()
    capsys.readouterr()

    code, _, err, _ = run(capsys, monkeypatch, ["drill", "--environment", "staging"], target, tmp_path)

    assert code == restore.REFUSED
    assert "SHA-256" in err
    assert tables(target) == 0


def test_a_target_with_tables_in_public_is_refused(s3, seeded, new_database, monkeypatch, capsys, tmp_path):
    back_up(seeded, monkeypatch)
    target = new_database()
    psql(target, "CREATE TABLE something_live(id int); INSERT INTO something_live VALUES (1);")
    capsys.readouterr()

    code, _, err, _ = run(capsys, monkeypatch, ["restore", "--environment", "staging"], target, tmp_path)

    assert code == restore.REFUSED
    assert "not empty" in err and "1 table" in err
    assert psql(target, "SELECT count(*) FROM something_live") == "1"


def test_a_target_older_than_the_dump_is_refused_with_the_version_needed(s3, new_database, monkeypatch, capsys, tmp_path):
    put_dump(s3, "--\n-- Dumped from database version 99.1\n-- Dumped by pg_dump version 99.1\n--\nCREATE TABLE t(id int);\n"
                 "-- PostgreSQL database dump complete\n")
    target = new_database()

    code, _, err, _ = run(capsys, monkeypatch, ["drill", "--environment", "staging"], target, tmp_path)

    assert code == restore.REFUSED
    assert "PostgreSQL 99 or newer" in err
    assert tables(target) == 0


def test_no_target_url_is_a_usage_error_naming_the_variable(s3, monkeypatch, capsys):
    code, _, err, _ = run(capsys, monkeypatch, ["restore", "--environment", "staging"])

    assert code == restore.USAGE
    assert "TARGET_DATABASE_URL" in err


def test_a_backup_that_is_not_there_is_refused(s3, new_database, monkeypatch, capsys):
    code, _, err, _ = run(capsys, monkeypatch, ["drill", "--environment", "staging", "--key", f"{PREFIX}nope.sql.gz"],
                          new_database())

    assert code == restore.REFUSED and "nope.sql.gz" in err


# --- A restore that fails partway (exit 4) ----------------------------------------------


def test_a_restore_that_fails_partway_leaves_public_empty(s3, seeded, new_database, monkeypatch, capsys, tmp_path):
    summary = back_up(seeded, monkeypatch)
    text = dump_text(s3, summary["key"])
    middle = text.index("CREATE TABLE")
    broken = text[:middle] + "CREATE TABLE public.half_done(id int);\nSELECT 1/0;\n" + text[middle:]
    put_dump(s3, broken, key=summary["key"])
    target = new_database()
    capsys.readouterr()

    code, _, err, report = run(capsys, monkeypatch, ["drill", "--environment", "staging"], target, tmp_path)

    assert code == restore.FAILED
    assert "division by zero" in err
    assert tables(target) == 0
    assert report is None


# --- list ----------------------------------------------------------------------------


def test_list_shows_recent_backups_newest_first_with_time_and_size(s3, monkeypatch, capsys):
    for stamp in ("20270110T093000Z", "20270110T113000Z", "20270110T103000Z"):
        put_dump(s3, f"-- {stamp}\n", key=f"{PREFIX}2027/01/10/backup-{stamp}.sql.gz", latest=False)

    code, out, err, _ = run(capsys, monkeypatch, ["list", "--environment", "staging"])

    assert code == 0, err
    lines = [line for line in out.splitlines() if "backup-" in line]
    assert [line.split()[0] for line in lines] == ["2027-01-10T11:30:00Z", "2027-01-10T10:30:00Z", "2027-01-10T09:30:00Z"]
    assert all("bytes" in line for line in lines)
    assert "latest.json" not in out


def test_list_finds_the_bucket_by_environment_and_never_mixes_them(s3, monkeypatch, capsys):
    put_dump(s3, "-- staging\n", latest=False)

    code, out, _, _ = run(capsys, monkeypatch, ["list", "--environment", "production"])

    assert code == 0
    assert "wedding-production-backups-111122223333" in out
    assert "backup-" not in out


# --- Nothing personal, no credential ---------------------------------------------------


def test_the_target_url_never_appears_in_output_or_errors(s3, seeded, new_database, monkeypatch, capsys, tmp_path):
    back_up(seeded, monkeypatch)
    capsys.readouterr()
    good = with_password(new_database())
    code, out, err, _ = run(capsys, monkeypatch, ["drill", "--environment", "staging"], good, tmp_path)
    assert code == 0, err
    assert "s3cretpw" not in out + err + (tmp_path / "report.json").read_text()

    unreachable = "postgresql://wedding_migrator:s3cretpw@127.0.0.1:1/postgres"
    code, out, err, _ = run(capsys, monkeypatch, ["restore", "--environment", "staging"], unreachable, tmp_path)
    assert code == restore.REFUSED
    assert "s3cretpw" not in out + err
    assert "can't reach the target" in err


def test_the_report_and_the_backup_log_line_carry_no_seed_persons_details(s3, seeded, new_database, monkeypatch, capsys, tmp_path):
    from wedding_api.seed_data import KNOWN_SEED_GUEST, KNOWN_SEED_STAFF

    back_up(seeded, monkeypatch)
    log_line = capsys.readouterr().out
    code, out, err, _ = run(capsys, monkeypatch, ["drill", "--environment", "staging"], new_database(), tmp_path)
    assert code == 0, err
    # The seed holds both (else this proves nothing).
    assert KNOWN_SEED_STAFF["name"] in dump_text(s3, json.loads(log_line)["key"])

    everything = log_line + out + err + (tmp_path / "report.json").read_text()
    for person in (KNOWN_SEED_GUEST, KNOWN_SEED_STAFF):
        for field in ("name", "email", "phone"):
            if field in person:
                assert person[field] not in everything, f"{field} in the output"


def test_the_download_is_deleted_after_a_restore_whatever_the_result(s3, seeded, new_database, monkeypatch, capsys, tmp_path):
    back_up(seeded, monkeypatch)
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    capsys.readouterr()

    code, *_ = run(capsys, monkeypatch, ["drill", "--environment", "staging", "--download-dir", str(downloads)], new_database())
    assert code == 0
    target = new_database()
    psql(target, "CREATE TABLE t(id int)")
    code, *_ = run(capsys, monkeypatch, ["drill", "--environment", "staging", "--download-dir", str(downloads)], target)
    assert code == restore.REFUSED

    assert list(downloads.iterdir()) == []


def test_needs_names_the_postgres_major_the_dump_needs(s3, seeded, monkeypatch, capsys):
    back_up(seeded, monkeypatch)
    capsys.readouterr()

    code, out, err, _ = run(capsys, monkeypatch, ["needs", "--environment", "staging"])

    assert code == 0, err
    major = int(subprocess.run(["pg_dump", "--version"], capture_output=True, text=True).stdout.split()[-1].split(".")[0])
    assert out.strip() == str(major)
