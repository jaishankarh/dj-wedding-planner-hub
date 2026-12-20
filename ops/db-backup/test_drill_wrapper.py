"""The Restore Drill wrapper, drill.sh (Spec 0.3, #123).

Runs the real script with a fake `aws` (it only asks for the region), the session's own
PostgreSQL binaries for the throw-away cluster and the restore tool behind a shim serving
moto's S3. Whatever happens (success, a refused restore, an interrupt), the cluster's data
directory and the downloaded backup must be gone afterwards; outside ap-south-1 it refuses.
"""

import gzip
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
DRILL = HERE / "drill.sh"
SHIM = HERE / "testing" / "restore_shim.py"
KEY = "db-backups/2027/01/10/backup-20270110T093000Z.sql.gz"
DUMP = (
    "--\n-- Dumped from database version 16.4\n-- Dumped by pg_dump version 16.4\n--\n"
    "SET statement_timeout = 0;\n"
    'CREATE TABLE "public"."environment_marker" (id smallint, environment text);\n'
    "INSERT INTO \"public\".\"environment_marker\" VALUES (1, 'staging');\n"
    'CREATE TABLE "public"."alembic_version" (version_num text);\n'
    "INSERT INTO \"public\".\"alembic_version\" VALUES ('0005');\n"
    "-- PostgreSQL database dump complete\n"
)


def pg_bin():
    for candidate in (os.environ.get("PG_BIN"), "/usr/lib/postgresql/16/bin"):
        if candidate and (Path(candidate) / "initdb").exists():
            return candidate
    pytest.skip("no PostgreSQL server binaries (initdb) here")


@pytest.fixture
def world(tmp_path):
    """A fake aws on PATH, the backup in a file the shim serves, and a TMPDIR the drill
    must leave empty. TMPDIR is under /tmp and world-readable so the postgres user (when
    the tests run as root) can reach the cluster's directory."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_aws = bin_dir / "aws"
    fake_aws.write_text('#!/bin/sh\n[ "$1 $2 $3" = "configure get region" ] && echo "${FAKE_AWS_REGION-ap-south-1}"\nexit 0\n')
    fake_aws.chmod(0o755)
    drill_tmp = Path(tempfile.mkdtemp(prefix="drill-test-", dir="/tmp"))
    drill_tmp.chmod(0o755)

    def backup(text=DUMP, sha256=None):
        body = gzip.compress(text.encode())
        path = tmp_path / "backup.sql.gz"
        path.write_bytes(body)
        objects = tmp_path / "objects.json"
        objects.write_text(json.dumps([{"key": KEY, "file": str(path), "sha256": sha256 or hashlib.sha256(body).hexdigest()}]))
        return objects

    env = {
        **{k: v for k, v in os.environ.items() if not k.startswith(("AWS_", "PG"))},
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "TMPDIR": str(drill_tmp),
        "PG_BIN": pg_bin(),
        "RESTORE_TOOL": f"{sys.executable} {SHIM}",
        "SHIM_OBJECTS": str(backup()),
        "SHIM_STARTED": str(tmp_path / "started"),
    }
    yield {"env": env, "tmp": drill_tmp, "backup": backup, "path": tmp_path}
    shutil.rmtree(drill_tmp, ignore_errors=True)


def leftovers(world):
    return sorted(p.name for p in world["tmp"].iterdir())


def drill(world, *args, **env):
    return subprocess.run(["bash", str(DRILL), *args], env={**world["env"], **env}, capture_output=True, text=True, timeout=180)


def test_a_drill_restores_reports_and_leaves_nothing_behind(world):
    result = drill(world, "staging")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "## Restore Drill report" in result.stdout
    assert "| Environment Marker | staging |" in result.stdout
    assert "| Schema revision | 0005 |" in result.stdout
    assert "removed the throw-away database and the downloaded backup" in result.stdout + result.stderr
    assert leftovers(world) == []


def test_a_refused_restore_leaves_nothing_behind(world):
    tampered = world["backup"](sha256="0" * 64)

    result = drill(world, "staging", SHIM_OBJECTS=str(tampered))

    assert result.returncode == 3, result.stdout + result.stderr
    assert "SHA-256" in result.stderr
    assert leftovers(world) == []


def test_an_interrupted_drill_leaves_nothing_behind(world):
    env = {**world["env"], "SHIM_SLEEP": "60"}
    proc = subprocess.Popen(["bash", str(DRILL), "staging"], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, start_new_session=True)
    started = world["path"] / "started"
    deadline = time.monotonic() + 120
    while not started.exists() and time.monotonic() < deadline and proc.poll() is None:
        time.sleep(0.2)
    assert started.exists(), proc.communicate()
    assert leftovers(world), "the cluster should exist while the drill runs"

    os.killpg(proc.pid, signal.SIGINT)  # what Ctrl-C does to the terminal's process group
    proc.communicate(timeout=60)

    assert proc.returncode != 0
    assert leftovers(world) == []


@pytest.mark.parametrize("region", ["us-east-1", "eu-west-1", ""])
def test_it_refuses_any_region_but_mumbai(world, region):
    result = drill(world, "staging", FAKE_AWS_REGION=region)

    assert result.returncode == 2
    assert "ap-south-1" in result.stderr
    assert leftovers(world) == []


def test_it_refuses_an_unknown_environment(world):
    result = drill(world, "dev")

    assert result.returncode == 2
    assert leftovers(world) == []
