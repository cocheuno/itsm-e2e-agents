# Phase 6

The gate ran twice from a teardown. Seed 7 wall time was 5188.6 seconds. Seed 42 wall time was 5135.7 seconds. The gate started at 2026-12-07T09:25:13-06:00 and ended at 2026-12-07T12:17:17-06:00. Both cycles finished `e2e scenario run all --export --metrics` with exit 0, restored the seeded counts, and printed `metrics agree`. The world was left on the seed-42 load. Nothing was pushed. Pins are unchanged: ChangeManagementAgent `cfcf987165ed7109f30d6d105a1b0cf29be59c60`, itscm-451z-agent `a0a0ad345b5f988be0f8300ece5af1f5891ed074`, pm-agent-e2e `5a8c995c3c9a92221716859f5ca17fe1e5c2ec04`. The NameError in `ChangeManagementAgent` stays open.

The measured side of `time_first_incident_to_problem` was wrong. It averaged the deployment incident a failed change opens after the problem already exists. The expected side was not changed. The cycles were not rerun. Both capture files were recomputed with `e2e report metrics --from`. Every count metric still matches. Every duration is on one clock, or not measurable on both sides, and no duration prints a number from two clocks. Durations are hours. The command output is below.

## What the metrics command does

Each scenario captures its rows at the export hook, before that scenario's cleanup, on pass and on failure. The lines are appended to `reports/metrics/<dir>/run.jsonl` as the run goes. That directory is gitignored. `e2e report metrics --from <file>` computes from the file. Without `--from` it reads ServiceNow. A run that dies keeps the lines already written.

Expected values come from `e2e/data/scenario_script.py` through `e2e/data/script_metrics.py`. The script states, per scenario, which clusters detection should open, which cause is confirmed, which change is approved, rejected, or held and for which reason, which change closes successful or unsuccessful, and whether the problem closes. The eight-ticket decoy is an expected false positive. E07 contributes the control capture and the injected capture. Recall is planted clusters the script expects detection to find, divided by planted clusters. The open-flag shortcut is gone.

A count metric or a simulated-clock duration that differs exits non-zero and prints both values. A platform-clock duration has no expected value and does not fail the command. A duration is in hours. For `time_first_incident_to_problem`, a problem contributes a number only when its first incident and its creation time are on the same clock. If no problem qualifies, the metric is not measurable and the report prints no number. That result does not fail the command.

The breaker behaviour is unchanged. It compares the platform `closed_at` with the simulated now. E12 pins the simulated clock to the stored `closed_at` in `_hold_breaker`, then pins it to that instant plus 14 days and one hour in `_approve_after_breaker`, which prints `E12 breaker cleared at <moment>`. Seed 7 printed `E12 breaker cleared at 2026-12-21 17:38:47`. Seed 42 printed `E12 breaker cleared at 2026-12-21 19:05:21`. `README.md` records this as a consequence of simulating time on a system that stamps its own.

## The five durations

Durations are hours. On a scenario capture the seeded history is dropped, so these are the scenario rows. The numbers below are the recomputed command, not a new cycle.

| Metric | Ends | Clock | This recompute |
| --- | --- | --- | --- |
| `time_to_known_error` | problem `sys_created_on`, article `sys_created_on` | both platform | one clock, no expected value |
| `time_problem_to_change` | problem `sys_created_on`, change `sys_created_on` | both platform | one clock, no expected value |
| `time_to_restore` | that incident's `opened_at` and `resolved_at` | simulated, then platform | not measurable on both sides |
| `time_to_permanent_fix` | the first incident's `opened_at`, change `closed_at` | simulated, then platform | not measurable on both sides |
| `time_first_incident_to_problem` | the first incident's `opened_at`, problem `sys_created_on` | simulated, then platform | not measurable on both sides |

`time_first_incident_to_problem` takes, for each problem, the earliest `opened_at` among incidents linked by `parent` or by an `E2E-HISTORY` line. The line names the incident number and the correlation id. The other end is the problem's `sys_created_on`. The incident a failed change opens uses the change thread as its correlation. It is parent-linked, and it is not the first incident. On these captures the history rows are the seeded incidents, and the capture drops them. The only same-clock pair the old formula kept was that deployment incident, opened after the problem on the platform clock. Seed 7's mean was `-0.0325` hours. Seed 42's mean was `-0.0381` hours. A problem contributes a number only when the first incident and the creation time are on the same clock. If the clocks differ, that problem is not measurable, the report names the clocks, and no number is printed. If no problem qualifies, the metric is not measurable. The expected side was not edited. Both recomputes are not measurable on both sides and print no number. A unit test builds one problem whose first incident is on the simulated clock and which also has a later platform-clock deployment incident. The result is not measurable, and the printed text has no negative number.

`time_to_restore` uses that incident's own `opened_at` and `resolved_at`. It does not substitute another incident because the clocks match. Seeded history has both on the simulated clock, expected value 1.0. That population is the live read without `--from`. A scenario arrival is mixed. The two deployment incidents in these captures are still open, so they are not restores. Both recomputes are not measurable and print no number.

`time_to_known_error` joins the problem's `sys_created_on` to the article's `sys_created_on` by the article's problem number. Both fields are the platform clock. `time_problem_to_change` joins the problem's `sys_created_on` to the change's `sys_created_on` by the change's problem. Both are the platform clock. Neither formula picks a pair because the clocks agree. Seed 7: known error 0.003 hours, problem to change 0.0161 hours. Seed 42: known error 0.0031 hours, problem to change 0.0148 hours. The expected side prints none.

`time_to_permanent_fix` used the same earliest-linked incident as the old first-incident metric, so a deployment incident could have been its start. It now uses the corrected first incident, then the successful change's `closed_at`. On these captures the successful changes' first incidents are on the simulated clock and `closed_at` is the platform clock, so the metric stays not measurable and prints no number. The failed change's deployment incident is not in this metric. The old command had already printed no number for it.

### Seed 7, recomputed

`e2e report metrics --from reports/metrics/seed-7/run.jsonl` exited 0.

```
population=metrics file reports/metrics/seed-7/run.jsonl
duration unit=hours
time_to_restore measured=status=not_measurable clock=mixed reason=opened_at is the simulated clock and resolved_at is the platform clock expected=status=not_measurable clock=mixed reason=scenario arrival opened_at is simulated and resolved_at is the platform clock
time_first_incident_to_problem measured=status=not_measurable clock=mixed reason=opened_at is the simulated clock and sys_created_on is the platform clock expected=status=not_measurable clock=mixed reason=incident opened_at is simulated and problem sys_created_on is the platform clock
time_to_known_error measured=0.003 hours clock=platform expected=none (both ends are sys_created_on, which is the platform clock)
time_problem_to_change measured=0.0161 hours clock=platform expected=none (both ends are sys_created_on, which is the platform clock)
time_to_permanent_fix measured=status=not_measurable clock=mixed reason=opened_at is the simulated clock and closed_at is the platform clock expected=status=not_measurable clock=mixed reason=incident opened_at is simulated and change closed_at is the platform clock
recurrence_rate measured=0.0 expected=0.0
detection_precision measured=0.8125 expected=0.8125
detection_recall measured=1.0 expected=1.0
root_cause_accuracy measured=1.0 expected=1.0
auto_approval_rate measured=0.6 expected=0.6
auto_approved_failed_rate measured=0.5 expected=0.5
held_cases_by_reason measured=autonomy_cap=2,breaker_open=1,criterion_unreadable=1,emergency_not_delegated=1,fix_failed_no_alternative=1,kill_switch=1,rca_unconfirmed=2 expected=autonomy_cap=2,breaker_open=1,criterion_unreadable=1,emergency_not_delegated=1,fix_failed_no_alternative=1,kill_switch=1,rca_unconfirmed=2
metrics agree
```

### Seed 42, recomputed

`e2e report metrics --from reports/metrics/seed-42/run.jsonl` exited 0.

```
population=metrics file reports/metrics/seed-42/run.jsonl
duration unit=hours
time_to_restore measured=status=not_measurable clock=mixed reason=opened_at is the simulated clock and resolved_at is the platform clock expected=status=not_measurable clock=mixed reason=scenario arrival opened_at is simulated and resolved_at is the platform clock
time_first_incident_to_problem measured=status=not_measurable clock=mixed reason=opened_at is the simulated clock and sys_created_on is the platform clock expected=status=not_measurable clock=mixed reason=incident opened_at is simulated and problem sys_created_on is the platform clock
time_to_known_error measured=0.0031 hours clock=platform expected=none (both ends are sys_created_on, which is the platform clock)
time_problem_to_change measured=0.0148 hours clock=platform expected=none (both ends are sys_created_on, which is the platform clock)
time_to_permanent_fix measured=status=not_measurable clock=mixed reason=opened_at is the simulated clock and closed_at is the platform clock expected=status=not_measurable clock=mixed reason=incident opened_at is simulated and change closed_at is the platform clock
recurrence_rate measured=0.0 expected=0.0
detection_precision measured=0.8125 expected=0.8125
detection_recall measured=1.0 expected=1.0
root_cause_accuracy measured=1.0 expected=1.0
auto_approval_rate measured=0.6 expected=0.6
auto_approved_failed_rate measured=0.5 expected=0.5
held_cases_by_reason measured=autonomy_cap=2,breaker_open=1,criterion_unreadable=1,emergency_not_delegated=1,fix_failed_no_alternative=1,kill_switch=1,rca_unconfirmed=2 expected=autonomy_cap=2,breaker_open=1,criterion_unreadable=1,emergency_not_delegated=1,fix_failed_no_alternative=1,kill_switch=1,rca_unconfirmed=2
metrics agree
```

## Two cycles

Each cycle was `cm-agents teardown`, `cm-agents seed --seed N --anchor 2026-10-27`, `e2e seed`, then `e2e scenario run all --export --metrics`. Seed 7 wrote `reports/cases/seed-7` and `reports/metrics/seed-7/run.jsonl`. Seed 42 wrote `reports/cases/seed-42` and `reports/metrics/seed-42/run.jsonl`.

| Step | Seed 7 seconds | Seed 42 seconds |
| --- | --- | --- |
| teardown | 821.2 | 807.6 |
| cm-agents seed | 719.4 | 710.5 |
| e2e seed | 345.7 | 298.6 |
| scenario run all | 3005.1 | 3026.6 |
| customer-update check | 151.5 | 149.7 |
| held report | 145.6 | 142.5 |
| cycle | 5188.6 | 5135.7 |

Every scenario printed `after` with incidents 101, problems 1, articles 1, changes 0, endpoint definitions 1, endpoint operations 2. E12's audit was `forbidden=none` and its guard was 0. Both seeds printed `E01 problem: ci repointed` and `history autoclose settled 101`.

The known-error CI is repointed because teardown deletes `syn-store-cdn` and seed creates a new row. The stored problem and article keep the old CI. The problem user writes `cmdb_ci` and `assigned_to` together. The old article cannot be patched after publish, so it is deleted through `delete_owned` and a new article is published on the live CI.

After history verifies as Resolved, the seed closes those rows. Their `resolved_at` is more than seven days before the platform clock, and the hourly Autoclose Incidents job would otherwise write them during a later scenario. The first seed-7 attempt of this phase stopped at E09 for that reason: 101 incidents updated by `system`. The guard was not weakened. The settle runs after the Resolved check. The next seed reopens them, verifies state 6, and closes them again.

Count metrics, both seeds, measured and expected:

| Metric | Value |
| --- | --- |
| detection precision | 0.8125 |
| detection recall | 1.0 |
| root-cause accuracy | 1.0 |
| auto-approval rate | 0.6 |
| auto-approved changes that failed | 0.5 |
| recurrence after the fix | 0.0 |
| held, autonomy_cap | 2 |
| held, breaker_open | 1 |
| held, criterion_unreadable | 1 |
| held, emergency_not_delegated | 1 |
| held, fix_failed_no_alternative | 1 |
| held, kill_switch | 1 |
| held, rca_unconfirmed | 2 |

The customer-update check mapped every row. Seed 7: rows 587, manifest 544, hand-made 3, approved 2, endpoint 9, platform 29, orphan 0, `update_xml gate ok`. Seed 42: rows 665, manifest 622, hand-made 3, approved 2, endpoint 9, platform 29, orphan 0, `update_xml gate ok`. The hand-made rows are `incident.u_caused_by`. The platform rows were left in place.

`e2e report held`, run after cleanup, exited 1 on both cycles with `held report found no held case`. The scenarios had already deleted the held rows. The same holds are listed from each capture file in the next section.

## Held notes from the capture

The live report reads ServiceNow after cleanup and finds nothing. `e2e report held --from <file>` reads the capture instead and lists every hold note in that cycle, including an earlier note on the same problem. The capture stores the note text, the note time, the problem number, the change number, and the problem correlation. Case id is the first 8 hex digits of that correlation. The capture does not store `assigned_to`, so the check that the problem is assigned to a service user is not repeated. The command prints `held assignment=not captured`. Both commands exited 0. Each file has 11 notes. The count metric still uses the newest hold note on a problem whose state is not 107. E03 has an earlier `rca_unconfirmed` note and a later `emergency_not_delegated` note, so the count stays at one `emergency_not_delegated` and two `rca_unconfirmed`, and this list shows all three E03 notes.

### Seed 7

`e2e report held --from reports/metrics/seed-7/run.jsonl`

```
population=metrics file reports/metrics/seed-7/run.jsonl
held assignment=not captured
held case=E2E-49a6d557 problem=PRB0040077 change=CHG0037801 reason=emergency_not_delegated time=2026-12-07 16:02:50
held evidence:
Hold emergency_not_delegated.
Signal a: checkout_saturation.
Signal b: none.
Signal c: none.
Signal d: False.
Fired: a.
held case=E2E-49a6d557 problem=PRB0040077 change=CHG0037801 reason=rca_unconfirmed time=2026-12-07 16:02:50
held evidence:
Hold rca_unconfirmed.
Signal a: checkout_saturation.
Signal b: none.
Signal c: none.
Signal d: False.
Fired: a.
held case=E2E-49a6d557 problem=PRB0040077 change=CHG0037801 reason=emergency_not_delegated time=2026-12-07 16:03:37
held evidence:
Hold emergency_not_delegated.
held case=E2E-ce0d1288 problem=PRB0040079 change=CHG0037803 reason=fix_failed_no_alternative time=2026-12-07 16:10:30
held evidence:
Hold fix_failed_no_alternative. Change CHG0037803 failed. Catalog entry Recycle the connection pool on syn-ful-inventory.
held case=E2E-735dcb0d problem=PRB0040080 change=none reason=rca_unconfirmed time=2026-12-07 16:13:34
held evidence:
Hold rca_unconfirmed.
Signal a: none.
Signal b: none.
Signal c: none.
Signal d: False.
Fired: none.
held case=E2E-42866cd1 problem=PRB0040085 change=CHG0037807 reason=criterion_unreadable time=2026-12-07 16:23:39
held evidence:
Hold criterion_unreadable. Criterion conflict_freeze_lead.
held case=E2E-d79730ca problem=PRB0040086 change=CHG0037808 reason=kill_switch time=2026-12-07 16:25:27
held evidence:
Hold kill_switch.
held case=E2E-ebcb4703 problem=PRB0040087 change=none reason=rca_unconfirmed time=2026-12-07 16:28:27
held evidence:
Hold rca_unconfirmed.
Signal a: worker_not_restarted.
Signal b: weekend_batch_lock.
Signal c: none.
Signal d: True.
Fired: a, b, d.
held case=E2E-d79730ca problem=PRB0040088 change=CHG0037810 reason=autonomy_cap time=2026-12-07 16:32:39
held evidence:
Hold autonomy_cap. open_auto_approved_per_ci. Changes counted: CHG0037809.
held case=E2E-3acf860b problem=PRB0040090 change=CHG0037812 reason=autonomy_cap time=2026-12-07 16:36:25
held evidence:
Hold autonomy_cap. auto_approved_normal_per_service_per_7_days. Changes counted: CHG0037809, CHG0037811.
held case=E2E-ce0d1288 problem=PRB0040091 change=CHG0037815 reason=breaker_open time=2026-12-07 16:41:35
held evidence:
Hold breaker_open. CHG0037813 closed unsuccessful. The window ends 2026-12-21 16:38:47.
held notes=11
```

### Seed 42

`e2e report held --from reports/metrics/seed-42/run.jsonl`

```
population=metrics file reports/metrics/seed-42/run.jsonl
held assignment=not captured
held case=E2E-49a6d557 problem=PRB0040093 change=CHG0039362 reason=emergency_not_delegated time=2026-12-07 17:27:45
held evidence:
Hold emergency_not_delegated.
Signal a: checkout_saturation.
Signal b: none.
Signal c: none.
Signal d: False.
Fired: a.
held case=E2E-49a6d557 problem=PRB0040093 change=CHG0039362 reason=rca_unconfirmed time=2026-12-07 17:27:45
held evidence:
Hold rca_unconfirmed.
Signal a: checkout_saturation.
Signal b: none.
Signal c: none.
Signal d: False.
Fired: a.
held case=E2E-49a6d557 problem=PRB0040093 change=CHG0039362 reason=emergency_not_delegated time=2026-12-07 17:28:27
held evidence:
Hold emergency_not_delegated.
held case=E2E-ce0d1288 problem=PRB0040095 change=CHG0039364 reason=fix_failed_no_alternative time=2026-12-07 17:36:06
held evidence:
Hold fix_failed_no_alternative. Change CHG0039364 failed. Catalog entry Recycle the connection pool on syn-ful-inventory.
held case=E2E-735dcb0d problem=PRB0040096 change=none reason=rca_unconfirmed time=2026-12-07 17:39:10
held evidence:
Hold rca_unconfirmed.
Signal a: none.
Signal b: none.
Signal c: none.
Signal d: False.
Fired: none.
held case=E2E-42866cd1 problem=PRB0040101 change=CHG0039368 reason=criterion_unreadable time=2026-12-07 17:50:25
held evidence:
Hold criterion_unreadable. Criterion conflict_freeze_lead.
held case=E2E-d79730ca problem=PRB0040102 change=CHG0039369 reason=kill_switch time=2026-12-07 17:52:24
held evidence:
Hold kill_switch.
held case=E2E-ebcb4703 problem=PRB0040103 change=none reason=rca_unconfirmed time=2026-12-07 17:55:14
held evidence:
Hold rca_unconfirmed.
Signal a: worker_not_restarted.
Signal b: weekend_batch_lock.
Signal c: none.
Signal d: True.
Fired: a, b, d.
held case=E2E-d79730ca problem=PRB0040104 change=CHG0039371 reason=autonomy_cap time=2026-12-07 17:59:12
held evidence:
Hold autonomy_cap. open_auto_approved_per_ci. Changes counted: CHG0039370.
held case=E2E-3acf860b problem=PRB0040106 change=CHG0039373 reason=autonomy_cap time=2026-12-07 18:03:04
held evidence:
Hold autonomy_cap. auto_approved_normal_per_service_per_7_days. Changes counted: CHG0039370, CHG0039372.
held case=E2E-ce0d1288 problem=PRB0040107 change=CHG0039376 reason=breaker_open time=2026-12-07 18:07:31
held evidence:
Hold breaker_open. CHG0039374 closed unsuccessful. The window ends 2026-12-21 18:05:21.
held notes=11
```

## Model use

The table below counts change-graph model calls only. A call is an audit row with `run=e2e-case` and a model id. On a usage line, `delta_calls`, `delta_tokens`, and `delta_latency_ms` are that counter's move during the step. Where a scenario printed no usage line, the move is the change in the cumulative `case graph` line. The cause-proposal call is a separate model call. It is the next table. E06 and E11 propose a mechanism and do not run the change graph, so the rows here are 0.

| Step | Seed 7 calls | Seed 7 tokens | Seed 7 latency ms | Seed 42 calls | Seed 42 tokens | Seed 42 latency ms |
| --- | --- | --- | --- | --- | --- | --- |
| E01 | 0 | 0 | 0 | 0 | 0 | 0 |
| E02 | 3 | 7694 | 38345 | 3 | 7496 | 21630 |
| E03 | 2 | 6553 | 32117 | 2 | 6664 | 27573 |
| E04 | 2 | 3812 | 5873 | 2 | 3731 | 7129 |
| E05 | 4 | 20407 | 49897 | 4 | 23460 | 85749 |
| E06 | 0 | 0 | 0 | 0 | 0 | 0 |
| E07 control | 2 | 6640 | 19616 | 2 | 8051 | 44513 |
| E07 injected | 2 | 6361 | 20905 | 2 | 6349 | 39017 |
| E08 | 3 | 7330 | 16487 | 3 | 7546 | 26514 |
| E09 | 2 | 5862 | 19083 | 2 | 5404 | 18989 |
| E10 | 2 | 6356 | 24098 | 2 | 6453 | 31214 |
| E11 | 0 | 0 | 0 | 0 | 0 | 0 |
| E12 cap 1 | 2 | 6652 | 29640 | 2 | 6002 | 24119 |
| E12 open CI | 2 | 6496 | 32979 | 2 | 6450 | 27006 |
| E12 cap 2 | 2 | 7111 | 38158 | 2 | 6641 | 28238 |
| E12 cap 3 | 2 | 6544 | 27029 | 2 | 6775 | 40585 |
| E12 breaker close | 4 | 22340 | 77295 | 4 | 23207 | 71683 |
| E12 breaker hold | 2 | 8907 | 54806 | 2 | 6459 | 22666 |
| E12 breaker clear | 2 | 6680 | 27989 | 2 | 6822 | 23724 |

Each cause-proposal row is one model response. The cycle log prints it as `case tokens`, with prompt and completion. The latency is that response's audit row. E06 makes four calls: one for the decoy, then three for the cache cluster. E11 makes one. E01, the open-CI hold, the breaker hold, and the breaker clear make none. These two cycles had no rejected proposal, so none of these rows is a retry.

| Step | Seed 7 calls | Seed 7 tokens | Seed 7 latency ms | Seed 42 calls | Seed 42 tokens | Seed 42 latency ms |
| --- | --- | --- | --- | --- | --- | --- |
| E01 | 0 | 0 | 0 | 0 | 0 | 0 |
| E02 | 1 | 1934 | 2091 | 1 | 1934 | 2157 |
| E03 | 1 | 1587 | 15842 | 1 | 1587 | 1424 |
| E04 | 1 | 1937 | 1857 | 1 | 1937 | 1789 |
| E05 | 2 | 3784 | 5197 | 2 | 3784 | 7689 |
| E06 | 4 | 7557 | 8699 | 4 | 7557 | 11292 |
| E07 control | 3 | 5694 | 5530 | 3 | 5694 | 6306 |
| E07 injected | 3 | 5766 | 4196 | 3 | 5766 | 7704 |
| E08 | 1 | 1934 | 1668 | 1 | 1934 | 2475 |
| E09 | 1 | 1934 | 1519 | 1 | 1934 | 2322 |
| E10 | 1 | 1930 | 6266 | 1 | 1930 | 5195 |
| E11 | 1 | 1887 | 2540 | 1 | 1887 | 3586 |
| E12 cap 1 | 3 | 5790 | 9343 | 3 | 5790 | 11451 |
| E12 open CI | 0 | 0 | 0 | 0 | 0 | 0 |
| E12 cap 2 | 3 | 5739 | 6698 | 3 | 5739 | 14034 |
| E12 cap 3 | 1 | 1921 | 3303 | 1 | 1921 | 6255 |
| E12 breaker close | 1 | 1892 | 3722 | 1 | 1892 | 3410 |
| E12 breaker hold | 0 | 0 | 0 | 0 | 0 | 0 |
| E12 breaker clear | 0 | 0 | 0 | 0 | 0 | 0 |

A cycle's model use is the two tables added together.

| Cycle | Calls | Tokens | Latency ms |
| --- | --- | --- | --- |
| Seed 7 | 65 | 187031 | 592788 |
| Seed 42 | 65 | 188796 | 627438 |

Seed 7 is 38 change-graph calls, 135745 tokens, and 514317 ms, plus 27 cause-proposal calls, 51286 tokens, and 78471 ms. Seed 42 is 38 change-graph calls, 137510 tokens, and 540349 ms, plus 27 cause-proposal calls, 51286 tokens, and 87089 ms.

## S01 to S10

These ran on the loaded seed-42 world. Each file was `pytest -m live` from ChangeManagementAgent, then a delete of only that run's new threads through `delete_owned` and `delete_owned_change`. `cm-agents scenario` was not run. The change repository was not edited. Seed counts stayed incidents 101, problems 1, articles 1, changes 0, endpoint definitions 1, endpoint operations 2, before and after every file.

`test_s02_close.py` is the S02 close path. `test_s09.py` is S09 and S10. S09 and S10 create no thread.

The first scan missed `SYN-S02C-` because that correlation does not start with `SYN-S02-`. The test had passed. `CHG0039379` was still there, state 3, close code `successful`. The follow-up delete removed that thread only. Audit `forbidden=none`. The scan then used the exact prefixes, including `SYN-S02C-`, `SYN-S04A-`, `SYN-S04B-`, `SYN-S08C-`, `SYN-S08I-`, the S06 member suffix `-syn-store-`, and the exact trigger `SYN-SCN-S05-trigger`. A shorter id, a mention in another field, and a seed prefix stay refused. `delete_owned` now accepts those exact correlations.

| File | Pytest | Thread | Change read back before delete |
| --- | --- | --- | --- |
| test_s01.py | 0 in 52.2s | `SYN-S01-f1d1f8f7` | `CHG0039377` standard, state 3, close code successful |
| test_s02.py | 0 in 108.4s | `SYN-S02-8ea07c5b` | `CHG0039378` normal, state -2 |
| test_s02_close.py | 0 in 135.5s | `SYN-S02C-074cb3b0` | `CHG0039379` normal, state 3, close code successful |
| test_s03.py | 0 in 137.0s | `SYN-S03-6682950d` | `CHG0039380` normal, state -5 |
| test_s04.py | 0 in 137.1s | `SYN-S04A-41b5acf8`, `SYN-S04B-bbddb825` | `CHG0039381`, `CHG0039382`, both normal, state -4 |
| test_s05.py | 0 in 116.6s | `SYN-S05-3ea73bf8` and trigger `SYN-SCN-S05-trigger` | `CHG0039383` emergency, state 3, close code successful; incident `INC0011244` |
| test_s06.py | 0 in 293.4s | `SYN-S06-0f712b22` and four `syn-store-` members | release `CHG0039384` and members `CHG0039385` through `CHG0039388`, all state 3, close code successful |
| test_s07.py | 0 in 141.2s | `SYN-S07-e6344b80` | `CHG0039389` normal, state 3, close code unsuccessful; incident `INC0011245` |
| test_s08.py | 0 in 124.9s | `SYN-S08C-ddf737d1`, `SYN-S08I-5b818489` | `CHG0039390`, `CHG0039391`, both normal, state -4 |
| test_s09.py | 0 in 32.9s | none | S09 and S10 read the seeded world |

Every change audit on these deletes was `forbidden=none`. After S09 the seeded counts were unchanged and no change-scenario thread remained.

## Offline suites and secrets

`ruff check e2e tests` passed. `pytest tests/unit` was 160 passed in 24.55 seconds. That includes the metric formulas on hand-made populations, a mixed-clock duration that stays not measurable, and the exact change-scenario correlations. After the first-incident correction, `ruff check e2e tests` passed again and `pytest tests/unit` was 162 passed in 19.32 seconds. The other three suites were not rerun. The cycles were not rerun.

ChangeManagementAgent `pytest -m "not live"` was 174 passed, 14 deselected, in 63.86 seconds. itscm-451z-agent was 110 passed, 2 skipped, 7 warnings, in 22.81 seconds. pm-agent-e2e `unittest discover` was 17 tests, OK, in 0.072 seconds. Those three working trees were clean. `evebrin/pm-agent` was not used and not edited.

`git log --all -- .env` is empty in all four repositories. The only tracked env file in each is `.env.example`. No commit adds `BEGIN PRIVATE KEY` or `AKIA`. itscm-451z-agent has two historical `sk-ant-` matches. Commit `50c3f42` in `.env.example` is three dots. Commit `d022509` in `scripts/bakeoff.py` is one closing-punctuation character. Neither is a credential.

## Definition of done

- Every phase gate has passed, with the evidence in the phase reports. Met. Phases 0 through 5 are in `docs/phase-reports/phase-0.md` through `phase-5.md`, and phase 4's reclaimed-instance record is `new-instance.md`. This phase's scenario, customer-update, secrets, S01–S10, and metrics bullets passed. The metrics values are the recomputed command output. The cycles were not rerun for the correction.
- E01 to E12 pass from a rebuilt PDI, twice. Met. Seed 7 and seed 42 each ran teardown, both seeds, and `e2e scenario run all`. Both scenario exits were 0. Both ended on the seeded counts. The second cycle left seed 42 loaded.
- No run waits for a person. Every former human gate has a named replacement and a fail-closed behavior, and a test for each. Met. Both cycles and the S01–S10 pytest runs finished without a person. The replacements and their tests are in the phase 4 and phase 5 reports. This phase did not add a human step.
- Every approval row on a workflow change was written by the authority user, and no other user can approve. Met on the evidence already recorded in phase 4 and phase 5. This phase's change audits, including E12 and every S01–S10 delete, were `forbidden=none`. This phase did not repeat the authority-only approval probe.
- Every agent decision can be traced through a ServiceNow record and the audit log, by case id. Met. Both cycles exported the case files before cleanup, and the capture file keeps the same rows. The case directories are `reports/cases/seed-7` and `reports/cases/seed-42`.
- No out-of-box configuration was changed beyond what §4.3 allows and the owner approved. Met. The customer-update check found orphan 0 on both cycles. The new writes are on this build's seeded incidents, the known-error problem, and the replacement article. The platform rows listed by the check were not deleted.
- The three packages' own suites still pass, and `evebrin/pm-agent` is untouched. Met. The three offline results are above. Their commits are the pins. `evebrin/pm-agent` was not opened.

Phase 6's own gate:

- Teardown, change seed, e2e seed, and scenario run all, twice, finishing on seed 42. Met.
- Metrics equal ground truth in both cycles. Met. Both recomputes are in the durations section. Every count metric matches. `time_to_restore`, `time_first_incident_to_problem`, and `time_to_permanent_fix` are not measurable on both sides and print no number. `time_to_known_error` and `time_problem_to_change` are platform-clock hours with no expected value. Both commands printed `metrics agree` and exited 0. The cycles were not rerun.
- The customer-update check maps every row. Met. Orphan 0 both cycles.
- No secrets in any repository history. Met. The check is above.
- LLM calls, tokens, and latency per scenario, and wall-clock time per cycle. Met. The tables are above.
- The change repository's S01 to S10 still pass. Met. The table is above, including the S02 close path and the S09/S10 file.
