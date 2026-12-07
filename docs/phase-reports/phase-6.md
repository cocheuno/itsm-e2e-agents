# Phase 6

The gate ran twice from a teardown. Seed 7 wall time was 5188.6 seconds. Seed 42 wall time was 5135.7 seconds. The gate started at 2026-12-07T09:25:13-06:00 and ended at 2026-12-07T12:17:17-06:00. Both cycles finished `e2e scenario run all --export --metrics` with exit 0, restored the seeded counts, and printed `metrics agree`. The world was left on the seed-42 load. Nothing was pushed. Pins are unchanged: ChangeManagementAgent `cfcf987165ed7109f30d6d105a1b0cf29be59c60`, itscm-451z-agent `a0a0ad345b5f988be0f8300ece5af1f5891ed074`, pm-agent-e2e `5a8c995c3c9a92221716859f5ca17fe1e5c2ec04`. The NameError in `ChangeManagementAgent` stays open. No formula and no expected value was edited after the live comparison.

One duration does not match. `time_first_incident_to_problem` is not measurable on the expected side. The measured side printed a platform-clock mean and the mixed-clock reason. The command did not fail, because a not-measurable expected value is not a mismatch under the approved rule. Both values are below. The count metrics match on both seeds.

## What the metrics command does

Each scenario captures its rows at the export hook, before that scenario's cleanup, on pass and on failure. The lines are appended to `reports/metrics/<dir>/run.jsonl` as the run goes. That directory is gitignored. `e2e report metrics --from <file>` computes from the file. Without `--from` it reads ServiceNow. A run that dies keeps the lines already written.

Expected values come from `e2e/data/scenario_script.py` through `e2e/data/script_metrics.py`. The script states, per scenario, which clusters detection should open, which cause is confirmed, which change is approved, rejected, or held and for which reason, which change closes successful or unsuccessful, and whether the problem closes. The eight-ticket decoy is an expected false positive. E07 contributes the control capture and the injected capture. Recall is planted clusters the script expects detection to find, divided by planted clusters. The open-flag shortcut is gone.

A count metric or a simulated-clock duration that differs exits non-zero and prints both values. A platform-clock duration has no expected value and does not fail the command. A metric whose two timestamps are on different clocks prints no number when every pair is mixed, and that result does not fail the command.

The breaker behaviour is unchanged. It compares the platform `closed_at` with the simulated now. E12 pins the simulated clock to the stored `closed_at` in `_hold_breaker`, then pins it to that instant plus 14 days and one hour in `_approve_after_breaker`, which prints `E12 breaker cleared at <moment>`. Seed 7 printed `E12 breaker cleared at 2026-12-21 17:38:47`. Seed 42 printed `E12 breaker cleared at 2026-12-21 19:05:21`. `README.md` records this as a consequence of simulating time on a system that stamps its own.

## The five durations

On a scenario capture the seeded history is dropped, so these are the scenario rows.

| Metric | Ends | Clock | This gate |
| --- | --- | --- | --- |
| `time_to_known_error` | problem `sys_created_on`, article `sys_created_on` | both platform | measurable, no expected value |
| `time_problem_to_change` | problem `sys_created_on`, change `sys_created_on` | both platform | measurable, no expected value |
| `time_to_restore` | incident `opened_at`, incident `resolved_at` | simulated, then platform | not measurable, no number |
| `time_to_permanent_fix` | incident `opened_at`, change `closed_at` | simulated, then platform | not measurable, no number |
| `time_first_incident_to_problem` | incident `opened_at`, problem `sys_created_on` | simulated for an arrival, platform for the problem | disagreement, below |

`time_to_restore` is measurable for seeded history, both ends on the simulated clock, expected value 1.0. That population is the live read without `--from`, not the scenario capture. The scenario capture reported it as not measurable on both seeds, and the expected side said the same. No number was printed.

`time_to_known_error` was 0.003 on seed 7 and 0.0031 on seed 42. `time_problem_to_change` was 0.0161 on seed 7 and 0.0148 on seed 42. Both are platform means. The expected side prints none.

`time_first_incident_to_problem`, seed 7: measured `-0.0325`, clock `platform`, reason `opened_at is the simulated clock and sys_created_on is the platform clock`. Expected status `not_measurable`, clock `mixed`, reason `incident opened_at is simulated and problem sys_created_on is the platform clock`.

Seed 42: measured `-0.0381` on the same platform clock, with the same reason. Expected status `not_measurable`, clock `mixed`, same expected reason.

The measured mean is the pairs that share one clock. A deployment incident is stamped on the platform clock at both ends, so it is included. A scenario arrival is mixed, so it is left out of the mean and becomes the reason string. The expected side treats the metric as not measurable for a scenario arrival. Neither side was changed. `failures` ignores a duration unless the expected status is `number` and the expected clock is `simulated`, so the command still printed `metrics agree`.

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

`e2e report held` exited 1 on both cycles with `held report found no held case`. The scenarios had already deleted the held rows. That is the report's result on a cleaned world, not a failed scenario.

## Model use

`prompt`, `completion`, and `llm_latency_ms` are the last proposal call on that line. `delta_calls`, `delta_tokens`, and `delta_latency_ms` are that step's addition. Where a scenario printed no usage line, the delta is the move in the cumulative `case graph` counter between the surrounding lines. E06 and E11 did not move that counter.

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

`ruff check e2e tests` passed. `pytest tests/unit` was 160 passed in 24.55 seconds. That includes the metric formulas on hand-made populations, a mixed-clock duration that stays not measurable, and the exact change-scenario correlations.

ChangeManagementAgent `pytest -m "not live"` was 174 passed, 14 deselected, in 63.86 seconds. itscm-451z-agent was 110 passed, 2 skipped, 7 warnings, in 22.81 seconds. pm-agent-e2e `unittest discover` was 17 tests, OK, in 0.072 seconds. Those three working trees were clean. `evebrin/pm-agent` was not used and not edited.

`git log --all -- .env` is empty in all four repositories. The only tracked env file in each is `.env.example`. No commit adds `BEGIN PRIVATE KEY` or `AKIA`. itscm-451z-agent has two historical `sk-ant-` matches. Commit `50c3f42` in `.env.example` is three dots. Commit `d022509` in `scripts/bakeoff.py` is one closing-punctuation character. Neither is a credential.

## Definition of done

- Every phase gate has passed, with the evidence in the phase reports. Not met. Phases 0 through 5 are in `docs/phase-reports/phase-0.md` through `phase-5.md`, and phase 4's reclaimed-instance record is `new-instance.md`. This phase's scenario, customer-update, secrets, and S01–S10 bullets passed. The metrics bullet is not fully met, because `time_first_incident_to_problem` does not equal its expected value. The values are in the durations section. The formulas were left as they are.
- E01 to E12 pass from a rebuilt PDI, twice. Met. Seed 7 and seed 42 each ran teardown, both seeds, and `e2e scenario run all`. Both scenario exits were 0. Both ended on the seeded counts. The second cycle left seed 42 loaded.
- No run waits for a person. Every former human gate has a named replacement and a fail-closed behavior, and a test for each. Met. Both cycles and the S01–S10 pytest runs finished without a person. The replacements and their tests are in the phase 4 and phase 5 reports. This phase did not add a human step.
- Every approval row on a workflow change was written by the authority user, and no other user can approve. Met on the evidence already recorded in phase 4 and phase 5. This phase's change audits, including E12 and every S01–S10 delete, were `forbidden=none`. This phase did not repeat the authority-only approval probe.
- Every agent decision can be traced through a ServiceNow record and the audit log, by case id. Met. Both cycles exported the case files before cleanup, and the capture file keeps the same rows. The case directories are `reports/cases/seed-7` and `reports/cases/seed-42`.
- No out-of-box configuration was changed beyond what §4.3 allows and the owner approved. Met. The customer-update check found orphan 0 on both cycles. The new writes are on this build's seeded incidents, the known-error problem, and the replacement article. The platform rows listed by the check were not deleted.
- The three packages' own suites still pass, and `evebrin/pm-agent` is untouched. Met. The three offline results are above. Their commits are the pins. `evebrin/pm-agent` was not opened.

Phase 6's own gate:

- Teardown, change seed, e2e seed, and scenario run all, twice, finishing on seed 42. Met.
- Metrics equal ground truth in both cycles. Not met for `time_first_incident_to_problem`. Met for the seven count metrics and for the other four durations under the one-clock rule. Both commands printed `metrics agree` and exited 0.
- The customer-update check maps every row. Met. Orphan 0 both cycles.
- No secrets in any repository history. Met. The check is above.
- LLM calls, tokens, and latency per scenario, and wall-clock time per cycle. Met. The tables are above.
- The change repository's S01 to S10 still pass. Met. The table is above, including the S02 close path and the S09/S10 file.
