# ITSM end-to-end agents

Incident, problem, and change run on one ServiceNow personal developer instance. Detection, root cause, and the change decision are code. A model proposes a mechanism and a plan. It does not approve a change.

Instance setup, the workstation, and `.env` are in the change repository's guide: [PDI and workstation setup](../ChangeManagementAgent/docs/setup/PDI_AND_WORKSTATION_SETUP.md). This file does not repeat those steps. Commands below use the virtualenv at `%LOCALAPPDATA%\venvs\itsm-e2e-agents`. The console script is `e2e`. Run them from this repository.

The change repository's commands use `%LOCALAPPDATA%\venvs\ChangeManagementAgent`. Its own runbook is [ChangeManagementAgent/docs/RUNBOOK.md](../ChangeManagementAgent/docs/RUNBOOK.md).

## What a person does once on a new instance

Two pieces are created by hand. The build detects a missing one. It does not create either.

The admin API role is `snc_basic_auth_api_access`. The setup guide's Part B5 grants it to the admin user when basic-auth restriction is active and enforced. Do not turn the restriction off. `cm-agents doctor` prints `admin login: failed` when that login returns HTTP 401 or 403, and `admin login: ok` when it does not.

The incident field is `incident.u_caused_by`, label "Caused by Change", type reference, reference `change_request`. The setup guide's Part B8 is the procedure. A missing column fails `cm-agents seed` with `SeedError: u_caused_by mismatch for <key>`. `cm-agents teardown` requires exactly one `sys_dictionary` row `name=incident^element=u_caused_by` and prints `incident.u_caused_by remains`. It does not delete the column.

Sign in to the ServiceNow developer site at least once a week so the instance is not reclaimed.

## Pins and the anchor

The simulated anchor is `2026-10-27`. Pass that anchor to `cm-agents seed`. Doctor compares each sibling repository's `HEAD` with `config/pins.json`. Do not move a pin to make a check pass.

Do not run `cm-agents scenario` from this repository or against this instance. That cleanup deletes rows whose correlation starts with `SYN-`, including this build's incidents. S01 through S10 are pytest modules in the change repository, each followed by a delete of that test's own thread.

## Commands

```text
cm-agents teardown
cm-agents seed --seed 42 --anchor 2026-10-27
e2e seed
e2e scenario run all --export --metrics --metrics-dir reports/metrics/seed-42
e2e report metrics --from reports/metrics/seed-42/run.jsonl
e2e report metrics
e2e report held
e2e report case E02 --out reports/cases
e2e teardown
```

`e2e seed` loads this build on top of the change seed. It does not take a seed argument. `e2e scenario run all` is E01 through E12. `--export` writes a viewer file before that scenario deletes its rows. `--metrics` appends the same moment to `run.jsonl` and, after the run, compares the file with the scenario script. `--metrics-dir` chooses the folder. Use a different folder per seed so the second cycle does not erase the first file.

`e2e report metrics --from <file>` computes from a capture. Without `--from` it reads what is still in ServiceNow and compares that with the seeded world. A count metric or a simulated-clock duration that differs exits non-zero and prints both values. A platform-clock duration has no expected value. A mixed-clock duration prints no number. Neither fails the command.

`e2e report held` lists open holds still in ServiceNow. A scenario deletes its rows, so the report finds none after a cleaned run. The capture file and the case file keep the hold.

## Demo

Start from a loaded seed 42 world.

```text
e2e scenario run E01 --export --export-dir reports/cases/demo
e2e scenario run E02 --export --metrics --export-dir reports/cases/demo --metrics-dir reports/metrics/demo
```

Open `reports/cases/demo/E02.json`. It is the case the viewer reads: the arrival, the detection, the confirmed mechanism, the approval, and the close. Then:

```text
e2e report metrics --from reports/metrics/demo/run.jsonl
```

E02's expected counts are precision 1, recall 1, root-cause accuracy 1, auto-approval 1, auto-approved failures 0, and recurrence 0. Time to restore for that arrival is not measurable, because `opened_at` is simulated and `resolved_at` is the platform clock.

## Limitations

The problem user can technically write a change, because `problem_coordinator` includes `sn_change_write`. The control is the audit trail. A scenario fails if the problem user, the incident user, or the authority user wrote a change field other than the authority user's `approval_history`.

Emergency and high-risk changes are held. The fix catalog supplies every plan. A failed rollback has no live run. The incidents, problems, and changes are synthetic. One E02 run raised `NameError: name 'Any' is not defined` inside the change graph. It was not reproduced, and `ChangeManagementAgent` was not edited. The note is in `docs/ASSUMPTIONS.md`.

The breaker compares the platform's `closed_at` with the simulated now. A close stamped in real time falls outside a simulated window that is still in October, so the breaker stays closed unless the scenario pins the simulated clock to the stored `closed_at`. E12 does that: it reads `closed_at`, pins the clock to that instant before the next decision, and pins again to that instant plus 14 days and one hour before the clear. The clear prints `E12 breaker cleared at <moment>`. This is a consequence of simulating time on a system that stamps its own.

## Where the numbers come from

The scenario script states, per scenario, which clusters detection should open, which cause is confirmed, which change is approved, rejected, or held, how a change closes, and whether the problem closes. `docs/ASSUMPTIONS.md` records the clocks and the five durations. On a scenario capture, time to known error and time from problem to change are measurable, both on the platform clock, with no expected value. Time to restore and time to the permanent fix are not measurable for a scenario arrival: the report names the two fields and their clocks and does not print a number. Time from the first incident to the problem is the case the phase 6 report records as a disagreement. The expected side says that metric is not measurable, because a scenario arrival's `opened_at` is simulated and the problem's `sys_created_on` is the platform clock. The measured side averages the pairs that share the platform clock, which the deployment incidents do, and it also prints the mixed-clock reason. That line does not fail the command. Time to restore is measurable for seeded history, on the simulated clock, and the expected value is one hour.
