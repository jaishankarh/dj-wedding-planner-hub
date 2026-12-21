# Hot Periods and warm pings

**What it does:** lets an Admin mark a stretch of time as a **Hot Period** (a short name, a start and an end in India time). While it lasts, an EventBridge Scheduler schedule pings the API every 5 minutes, so one API instance is always warm and the first relative to open a link doesn't wait through a cold start. Nothing is provisioned: outside Hot Periods the app is cold and costs nothing ([ADR-013](../../adr/013-aws-mumbai-and-supabase-with-hourly-backups.md), amended 2026-12-17). Spec 4.5 (#26), ticket #185. Ceremony default Hot Periods (#193, below) and the "keep the app ready for 6 hours" offer when starting a Bulk Run (Spec 4.5's Bulk tickets) build on this page.

## How it works

One module, `api/src/wedding_api/hot_periods.py`, is the only writer of the table and the only caller of the scheduler provider.

- **Data:** `hot_periods` (migration `0031`, expand): `id`, `name` (1–80), `starts_at`, `ends_at` (`timestamptz`, shown in India time), `enabled`, `ceremony_id` (null for one an Admin added; set by #193 for a Ceremony's default), `schedule_name` (`hot-period-<id>`), `schedule_state`, `created_by`, `updated_by` and times. Rows are kept until the Wind-down deletes everything.
- **State** (from the clock and `enabled`, never stored): `upcoming`, `active`, `ended`, or `off` (switched off and not yet ended).
- **Schedule state** (stored): `in_place` (the schedule exists and matches the row), `not_in_place` (the last scheduler call failed) or `deleted` (no schedule: switched off or ended).
- **Reconcile:** every write saves the row first, then makes the schedule match it and records the outcome. A Hot Period that is on and not yet ended wants a schedule (`scheduler.put`, create or update); one that is switched off or ended wants none (`scheduler.delete`, the row stays). A scheduler failure is **not** an error to the caller: the row is saved, `schedule` reads `not_in_place` and one `hot period schedule failed` warning is logged (ids and the code `scheduler_refused` only). **Retry** reconciles again. **Delete** removes the schedule first; if the scheduler refuses, the row stays (switched off, `not_in_place`, `502 scheduler_unavailable`) so nothing is left running that nobody can see; Retry, then delete again.
- **Ended periods:** the schedule is created with `ActionAfterCompletion=DELETE`, so AWS removes it after the end date; listing also deletes the schedule of any ended period still marked in place, and keeps the row.
- **Rules:** a name of 1–80 characters; times are ISO, without an offset meaning India time; the end must follow the start, be in the future and at most 14 days after the start (`invalid_name`, `invalid_time`, `ends_before_start`, `ends_in_the_past`, `too_long`, all `422`); an ended Hot Period can't be changed (`409 already_ended`).

### Ceremony default Hot Periods (#193)

`api/src/wedding_api/ceremony_hot_periods.py` keeps one default Hot Period per dated Ceremony: the `hot_periods` row whose `ceremony_id` names it (migration `0033`, expand: a partial unique index, one default per Ceremony; the column came with `0018`). `sync(engine, scheduler, ceremony_id, by, now)` makes the row match the Ceremony, then reconciles its schedule:

- dated: the row exists on that date, 06:00 to 23:59 India time, on. If it exists already, the date moves and the **hours of the day and `enabled` stay** (so a switched-off default stays off across Schedule Changes, and changed hours survive);
- *Date to be announced* or removed (`removed_at`): the schedule is deleted, then the row. If the scheduler refuses, the row stays switched off and `not_in_place` (Retry, then Delete).

`schedule_changes_router` calls `sync` **after** the confirm transaction commits (the scheduler can't join it); a proposal never calls it. A failure there is logged (`ceremony hot period sync failed`, ids only) and does not undo the Schedule Change. Ceremony removal has no route yet: `sync` already handles `removed_at`, so a future removal route only has to call it. The seed (`seed_ceremonies.hot_periods_step`) inserts the defaults of the dated seed Ceremonies with `schedule_state = not_in_place` (no scheduler in a seed); the first move or **Retry** puts the schedule in place. List and read answers carry `ceremony_id` and `ceremony_name`; the screen groups **Ceremony days** apart from **Added by hand**, hides Delete and the name field for defaults. A Hot Period's name is the Ceremony's name at the last sync. Logs never carry Ceremony names.

### Endpoints

All need **Manage Hot Periods** (`manage_hot_periods`, group Setup, Admin by default; the Super Admin holds it; grantable by the Super Admin). Everything else gets the fixed `403` and no data.

| Route | Does |
| :-- | :-- |
| `GET /api/hot-periods` | every Hot Period, soonest first: `id`, `name`, `starts_at`, `ends_at` (India time, `+05:30`), `enabled`, `state`, `schedule`, `schedule_name`, `ceremony_id` |
| `POST /api/hot-periods` | add (`name`, `starts_at`, `ends_at`); `201` with the Hot Period, whose `schedule` may be `not_in_place` |
| `PATCH /api/hot-periods/{id}` | any of `name`, `starts_at`, `ends_at`, `enabled` (switch off or on) |
| `POST /api/hot-periods/{id}/retry` | reconcile the schedule again |
| `DELETE /api/hot-periods/{id}` | delete the schedule, then the row (`204`) |

### The warm ping

`POST /events` with `{"command": "warm-ping"}` (`api/src/wedding_api/events.py`). EventBridge Scheduler invokes the API function with that JSON as the event; the **Lambda Web Adapter** forwards an event that isn't an HTTP request to its pass-through path, which the stack sets explicitly (`AWS_LWA_PASS_THROUGH_PATH=/events`). The handler runs `SELECT 1` through the pool (the cheap part of `/api/health`), reads no Household data and writes **one** log line, `warm ping` with `result` `ok` (or `database-unreachable` with `503`); the generic `request` line is skipped for this route (`request_ids.QUIET_ROUTES`). Only AWS can reach it: the function URL needs an AWS-signed request and CloudFront sends only `/api/*` and the web app to it. Another job registers its own command with `events.register(command, handler)`; an unknown command is `400 unknown_event`. The route is in the route inventory's `PUBLIC` list for that reason.

### Scheduler provider

`Scheduler` (`providers/__init__.py`): `put(name, starts_at, ends_at, payload)` creates or updates, `delete(name)` ignores a missing one; failures raise `ProviderError` with no details. The fake (`FakeScheduler`) records schedules in `scheduler/schedules.json` under `FAKE_PROVIDER_DIR` and has `schedules()` and `failing = True` for tests and for trying the *not in place* path; `EventBridgeScheduler` (`providers/aws.py`) creates `rate(5 minutes)` in `Asia/Kolkata` with `StartDate`, `EndDate`, a flexible window of `OFF`, no retries (the next ping is five minutes away) and the warm-ping payload as the target's `Input`. See [providers](providers.md#eventbridge-scheduler-adapter-staging-and-production).

### Infrastructure

In `infra/modules/app` (applied only by the deploy workflows): the **API role** may `scheduler:CreateSchedule`, `UpdateSchedule` and `DeleteSchedule` only on `schedule/<group>/hot-period-*` (not the backup schedule, not other groups) and `iam:PassRole` only for the scheduler role, only to `scheduler.amazonaws.com`; the **scheduler role** gets `lambda:InvokeFunction` on the API function and nothing else here. The stack writes `schedule-group`, `scheduler-role-arn` and `warm-ping-target-arn` to SSM (`/wedding/<env>/…`, the API's settings `SCHEDULE_GROUP`, `SCHEDULER_ROLE_ARN`, `WARM_PING_TARGET_ARN`); staging and production refuse to start without them. A pull request that changes these shows in the plan; nothing is changed by hand.

### Screens

`/hot-periods` (`web/src/HotPeriods.tsx`, 390 px): the list with each period's name, times, state and whether its schedule is in place (with **Retry** when it isn't), **Edit**, **Switch off/on** and **Delete** (asks first), and the add/change form below. A **Hot Periods** link on the home screen for holders.

Edits to a default through the same `PATCH` routes (switch off, hours) are the only supported changes; `DELETE` works on it too (the next date change creates a new one), but the screen doesn't offer it.

## Permissions and access checks

`require("manage_hot_periods")` on every route, listed in the route inventory like any other. The warm ping reads no Household data, so it has no cross-Household test; a test proves it runs exactly `SELECT 1`.

## Tests

- `api/tests/test_hot_periods.py`, through the HTTP API with the fake scheduler: add, edit, switch off and on, delete and ended periods change the schedules (`rate(5 minutes)`, `Asia/Kolkata`, start and end instants, payload); invalid input is refused and schedules nothing; a scheduler failure leaves *not in place* and Retry fixes it, a failed delete keeps the row; failure logs carry ids and a code only; `403` and no data without the Permission, `401` signed out, a grant lets an Inviter in; the route inventory; the warm ping (one line, only `SELECT 1`, unknown events refused, unreachable database `503`).
- `api/tests/test_ceremony_hot_periods.py` (#193), through the HTTP API with the fake scheduler: the seed's defaults, a first date confirmed, a proposal moving nothing, a move, changed hours and switched-off state surviving a move, *Date to be announced*, a removed Ceremony, a refusing scheduler, `403`, no Ceremony name in logs.
- `api/tests/test_scheduler_contract.py`: the same behaviour from the fake and from EventBridge Scheduler under moto (create, update in place, delete twice, start and end dates, timezone, bad names and ranges refused, a refused call is a `ProviderError` without details).
- `api/tests/test_provider_startup.py`: the scheduler provider's settings are required outside dev, the fake is refused there and the AWS adapter in dev.
- `infra/modules/app/tests/test_hot_period_schedules.py` and `infra/modules/parameters/tests/`: the IAM above and the three parameters.
- `web/src/HotPeriods.test.tsx` and `web/e2e/hot-periods.e2e.ts`: the screen, a Coordinator refused.

## Known issues and past bugs

- None yet. The real EventBridge Scheduler and the Web Adapter's pass-through have been exercised against moto and the HCL tests only; the first staging deploy is the first real test: add a Hot Period for the next 10 minutes and read the logs ([RUNBOOK → Check a Hot Period's warm pings](../../RUNBOOK.md#check-a-hot-periods-warm-pings)).
