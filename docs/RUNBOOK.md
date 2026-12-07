# Runbook

Instance setup, the workstation, and `.env` are in the change repository: [PDI and workstation setup](../../ChangeManagementAgent/docs/setup/PDI_AND_WORKSTATION_SETUP.md). Do not print or commit `.env` values. Commands in this file run from `itsm-e2e-agents` unless the line says otherwise.

The virtualenv is `%LOCALAPPDATA%\venvs\itsm-e2e-agents`. Its console script is `e2e` (`Scripts\e2e.exe` on Windows). The change repository's virtualenv is `%LOCALAPPDATA%\venvs\ChangeManagementAgent`, and its console script is `cm-agents`.

Sign in to the ServiceNow developer site at least once a week so the instance is not reclaimed.

## Hand work the build does not do

Part B5 of the setup guide grants `snc_basic_auth_api_access` to the admin user when basic-auth restriction is active and enforced. Leave the restriction on. `cm-agents doctor` prints `admin login: failed` on HTTP 401 or 403 and `admin login: ok` otherwise.

Part B8 adds `incident.u_caused_by`: column name exactly `u_caused_by`, label "Caused by Change", type reference, reference `change_request`. `cm-agents seed` raises `SeedError: u_caused_by mismatch for <key>` when the column is missing or the stored value does not match. `cm-agents teardown` reads `sys_dictionary` for `name=incident^element=u_caused_by`, requires one row, and prints `incident.u_caused_by remains`. It does not delete the field.

## Order of a full cycle

The anchor is `2026-10-27`. Finish on seed 42 when a gate runs both seeds. `e2e seed` has no seed argument. It loads this build onto whatever change seed is on the instance. The local world is built for seed 42. A seed 7 change load can fail `e2e seed` when a configuration item name from the world is absent. Stop and report that. Do not invent a CI.

From `ChangeManagementAgent`:

```text
cm-agents teardown
cm-agents seed --seed 42 --anchor 2026-10-27
```

From `itsm-e2e-agents`:

```text
e2e seed
e2e scenario run all --export --metrics --export-dir reports/cases/seed-42 --metrics-dir reports/metrics/seed-42
e2e report metrics --from reports/metrics/seed-42/run.jsonl
```

`reports/` is gitignored. The metrics file is appended as each scenario finishes, before that scenario's cleanup, including a scenario that fails. A dead run keeps the lines already written. `e2e report metrics` without `--from` reads ServiceNow. After a cleaned run that is the seeded world: time to restore is one simulated hour, and the count metrics are null.

A difference on a count metric or on a simulated-clock duration exits non-zero and prints both values. Do not edit the formula or the scenario script to force them to match until you know which side is wrong.

## Reports

`e2e report held` lists each open problem whose newest note is a known hold. It prints the reason and the evidence. It exits non-zero when no held case remains. That is the state after a scenario run, because each scenario deletes its rows. The hold counts for the run are in the metrics file.

`e2e report case E02 --out reports/cases` writes one viewer file from the rows still in ServiceNow. During `e2e scenario run --export` the file is written before cleanup, so the case is still there.

## Scenarios that are not this CLI

Do not run `cm-agents scenario` on this instance. Its cleanup deletes `SYN-` rows that are not part of the change seed, including this build.

S01 through S10 are pytest files in the change repository, `tests/live/test_s01.py` through `tests/live/test_s10.py`. Run one, then delete only that test's thread. The delete reads each row back before it removes it. Do not use the change repository's scenario cleanup for that delete.

Offline suites, from each repository's virtualenv, are `python -m pytest` with the live tests ignored. This repository's default pytest already ignores `tests/live`.

## Demo

With seed 42 loaded:

```text
e2e scenario run E01 --export --export-dir reports/cases/demo
e2e scenario run E02 --export --metrics --export-dir reports/cases/demo --metrics-dir reports/metrics/demo
e2e report metrics --from reports/metrics/demo/run.jsonl
```

Show `reports/cases/demo/E02.json` and the metrics comparison. E02 should agree on the count metrics. Say that time to restore for the arrival is not measurable. The two clocks are in `docs/ASSUMPTIONS.md`.

## Limitations

The problem user can write a change. Scenarios check `sys_audit` and fail if that user, the incident user, or the authority user wrote a forbidden change field. The authority user may write `approval_history` only.

Emergency and high-risk changes are held. The fix catalog supplies every plan. A failed rollback has no live run. The data is synthetic. The open `NameError` in the change graph is recorded in `docs/ASSUMPTIONS.md` and is not fixed here.

The breaker compares the platform's `closed_at` with the simulated now. A real-time close is outside a simulated October window, so the breaker stays closed unless the scenario pins the clock. E12 reads the stored `closed_at`, pins the simulated clock to that instant before the hold, and pins it to that instant plus 14 days and one hour before the clear. The log line is `E12 breaker cleared at <moment>`. This is a consequence of simulating time on a system that stamps its own.

Of the five duration metrics, a scenario capture can measure two, both on the platform clock, with no expected value: time to known error, and time from the problem to the change. Time to restore and time to the permanent fix are not measurable for a scenario arrival, and the report does not print a number for them. Time from the first incident to the problem is not measurable on a scenario capture: the first incident's `opened_at` is simulated and the problem's `sys_created_on` is the platform clock, and the report prints no number. A deployment incident is not that first incident. Durations are hours. Time to restore is measurable on the seeded history, simulated clock, expected value one hour.
