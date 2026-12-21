"""Scheduler contract (Spec 4.5, #185): the same behaviour from the fake and from EventBridge
Scheduler under moto, in Mumbai."""

import json
from datetime import UTC, datetime

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from wedding_api.providers import ProviderError
from wedding_api.providers.aws import EventBridgeScheduler
from wedding_api.providers.fake import FakeScheduler

REGION = "ap-south-1"
GROUP = "wedding-test-schedules"
TARGET = "arn:aws:lambda:ap-south-1:123456789012:function:wedding-test-api"
ROLE = "arn:aws:iam::123456789012:role/wedding-test-scheduler"
START = datetime(2027, 1, 5, 12, 30, tzinfo=UTC)
END = datetime(2027, 1, 5, 18, 30, tzinfo=UTC)
PING = {"command": "warm-ping"}


class Harness:
    def __init__(self, scheduler, read, break_it):
        self.scheduler, self.read, self.break_it = scheduler, read, break_it


@pytest.fixture(params=["fake", "aws"])
def harness(request, tmp_path, monkeypatch):
    if request.param == "fake":
        fake = FakeScheduler(tmp_path)

        def read(name):
            held = fake.schedules().get(name)
            return held and {
                "expression": held["expression"], "timezone": held["timezone"], "payload": held["payload"],
                "starts_at": datetime.fromisoformat(held["starts_at"]), "ends_at": datetime.fromisoformat(held["ends_at"]),
            }

        def break_it():
            fake.failing = True

        yield Harness(fake, read, break_it)
        return
    for key, value in (("AWS_DEFAULT_REGION", REGION), ("AWS_ACCESS_KEY_ID", "testing"), ("AWS_SECRET_ACCESS_KEY", "testing")):
        monkeypatch.setenv(key, value)
    with mock_aws():
        client = boto3.client("scheduler", region_name=REGION)
        client.create_schedule_group(Name=GROUP)
        scheduler = EventBridgeScheduler(client, GROUP, TARGET, ROLE)

        def read(name):
            try:
                got = client.get_schedule(Name=name, GroupName=GROUP)
            except client.exceptions.ResourceNotFoundException:
                return None
            assert got["Target"]["Arn"] == TARGET and got["Target"]["RoleArn"] == ROLE
            assert got["State"] == "ENABLED" and got["ActionAfterCompletion"] == "DELETE"
            return {
                "expression": got["ScheduleExpression"], "timezone": got["ScheduleExpressionTimezone"],
                "payload": json.loads(got["Target"]["Input"]),
                "starts_at": got["StartDate"], "ends_at": got["EndDate"],
            }

        def break_it():
            denied = ClientError({"Error": {"Code": "AccessDeniedException", "Message": "arn:aws:... 123456789012"}}, "op")

            class Refusing:
                exceptions = client.exceptions

                def __getattr__(self, name):
                    def call(**kwargs):
                        raise denied

                    return call

            scheduler._client = Refusing()

        yield Harness(scheduler, read, break_it)


def test_put_creates_a_five_minute_schedule_between_the_two_dates_in_india_time(harness):
    harness.scheduler.put("hot-period-a", START, END, PING)

    got = harness.read("hot-period-a")
    assert got["expression"] == "rate(5 minutes)"
    assert got["timezone"] == "Asia/Kolkata"
    assert got["payload"] == PING
    assert (got["starts_at"].astimezone(UTC), got["ends_at"].astimezone(UTC)) == (START, END)


def test_put_again_updates_the_schedule_in_place(harness):
    harness.scheduler.put("hot-period-a", START, END, PING)

    later = datetime(2027, 1, 6, 18, 30, tzinfo=UTC)
    harness.scheduler.put("hot-period-a", START, later, PING)

    assert harness.read("hot-period-a")["ends_at"].astimezone(UTC) == later


def test_delete_removes_the_schedule_and_a_missing_one_is_not_an_error(harness):
    harness.scheduler.put("hot-period-a", START, END, PING)

    harness.scheduler.delete("hot-period-a")
    harness.scheduler.delete("hot-period-a")

    assert harness.read("hot-period-a") is None


def test_schedules_are_independent(harness):
    harness.scheduler.put("hot-period-a", START, END, PING)
    harness.scheduler.put("hot-period-b", START, END, PING)

    harness.scheduler.delete("hot-period-a")

    assert harness.read("hot-period-b") is not None


@pytest.mark.parametrize(
    "name, start, end",
    [("", START, END), ("has space", START, END), ("hot-period-a", END, START), ("hot-period-a", START.replace(tzinfo=None), END)],
)
def test_a_bad_name_or_range_is_refused(harness, name, start, end):
    with pytest.raises(ProviderError):
        harness.scheduler.put(name, start, end, PING)


def test_a_refused_call_raises_a_provider_error_without_details(harness):
    harness.break_it()

    with pytest.raises(ProviderError) as put_error:
        harness.scheduler.put("hot-period-a", START, END, PING)
    with pytest.raises(ProviderError):
        harness.scheduler.delete("hot-period-a")
    assert "123456789012" not in str(put_error.value)
