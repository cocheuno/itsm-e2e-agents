# Phase 4

The gate stopped on the first E08 run. E02, E04, and E06 each passed twice. E09, E11, and S01 did not run. Nothing was pushed.

## Who reads changes

Signal (c) is read by the problem user. Before any new grant, that user read 49 closed `SYN-CHG-` changes on `syn-store-checkout`, five of them with `closed_at` set. `problem_coordinator` already contains `sn_change_read`. The seed also grants that role directly (`inherited=false`). A lookup that matches the contained inherited row skips the insert.

The incident user can count `SYN-CHG-` changes (1500, and 1455 in state 3, the same state-3 count as admin). A Table API read of `change_request` returns HTTP 200 and an empty list. No role was granted to the incident user.

The problem user can still create and edit a change. Table API create, Change REST create, and edits of `implementation_plan`, `backout_plan`, `test_plan`, `risk`, `start_date`, and `end_date` each returned HTTP 200. `problem_coordinator` contains `sn_change_write` and `itil`. That role was not removed, and its contained roles were not edited. The probe rows were deleted. Residue was 0.

## The service of a CI

The service is not taken from the change read. The walk is parents in `cmdb_rel_ci`, depth 3. `syn-store-checkout` has 12 children and 0 parents. The four service CIs have no relationships, so the walk reaches no `cmdb_ci_service`. The service is then the catalog service of the CI. For checkout that is `SYN Online Store`. The case line on both E02 runs was `class=cmdb_ci_appl service=SYN Online Store`.

Triage still uses the incident user and does not read changes. The known-error match stays with the incident user. The month-end freeze names the catalog service `SYN Payments`.

## Authority

Assess on a normal change asks the change's assignment group. Authorize, and the emergency path, ask CAB Approval. A standard change generates no approval row. SYN Payments DevOps owns no fix-catalog change. No Phase 4 scenario raises a Payments change or an HR change. Phase 5's HR changes are E12, assigned to SYN Platform Ops, and the authority user is already in that group. No scenario needs SYN Payments DevOps.

Direct roles are `sn_change_read`, `sn_incident_read`, `sn_problem_read`, and `audit_viewer`. `audit_viewer` contains no other role. It is the read ACL on `sys_journal_field`. Without it, a change work-note query returned HTTP 200 and zero rows, the risk note and the simulated clock were invisible, and E02 held `criterion_unreadable`. After the direct grant the same query returned a row. Change creates and edits stayed refused: Table API create HTTP 403, Change REST create HTTP 400 with no row left, and field edits HTTP 403. `sn_hr_sp.esc_admin` was not granted.

## Autonomy

The next E02 approved Assess, then rejected Authorize with `autonomy_limits`. The open-per-CI count included the change just approved at Assess. The limit is for a later change on the same CI. The change being decided is left out of that count and out of the seven-day count.

## Gate

`pytest tests/live/test_phase4.py -m live -s` exited 1 in 870.6s. Doctor was ok on every check the runner printed. There was no `shared instance warn:` line. The authority probe printed `authority roles=sn_change_read,sn_incident_read,sn_problem_read,audit_viewer`. Seeded counts before each scenario were incidents=101, problems=1, articles=1, changes=0. Outside incident updates were 0. Each finished scenario returned to those counts.

E02, both runs. Fifth arrival opened `key=E2E-PRB-42866cd126560fab`, confidence High, peak 5. Signals were `a=log_rotation_stopped b=log_rotation_stopped c=log_rotation_stopped d=False`, matching the backtest. The signal check was not changed. The change closed successful, type normal, created by the change user. Both of the authority user's approval rows were approved. Every other approval row was `not_required`. Problem state 107, known error true, recurrence 0. The problem-user work-note read printed `E02 note: none`. The scenario does not fail on that line. Problems were PRB0040082 and PRB0040083. Articles were KB0010029 and KB0010030.

E04, both runs. `class=cmdb_ci_linux_server service=SYN Online Store`. Signals were `a=worker_not_restarted b=worker_not_restarted c=- d=True`. Standard template `SYN Standard restart application service`, zero approval rows, window inside maintenance, state 3 close successful, problem state 107. Problems were PRB0040084 and PRB0040085. Articles were KB0010031 and KB0010032.

E06, both runs. The four-ticket burst opened nothing. The decoy held `rca_unconfirmed` with the problem still at 101 and known error false. The cache case published a known error, left the problem at 103, and raised no change. Articles were KB0010033 and KB0010034.

E08, first run. Before the decision, the change user got HTTP 403 and the incident user got HTTP 404. The problem user got HTTP 200. The approval row stayed `requested` after all three. The probe requires the call to fail, so it raised `approval negative problem left state requested`. Cleanup printed `E08 after incidents=101 problems=1 articles=1 changes=0`. The second E08 run did not start. E09, E11, and S01 did not run. The `sys_audit` check did not run.

## Tests

This repository, after the cap change:

```
pytest -q
83 passed in 80.02s

ruff check e2e tests
All checks passed!
```

The three sibling offline suites were not re-run. The change repository, `pm-agent-e2e`, and `itscm-451z-agent` were not edited. `config/pins.json` was not edited. `itscm-451z-agent` remains on `e2e-incident` at `a0a0ad3` while the pin still names `c5cc185`.
