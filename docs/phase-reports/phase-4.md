# Phase 4

The gate stopped on the first E02 run. The authority membership change is in place. Condition (e) does not apply. Nothing was pushed.

## Incident create

Any authenticated user can create an incident on this PDI. The active create script sets `answer = true` unless the record is an accepted major incident. The negative probe no longer treats that create as a failure. It now requires that the authority user cannot edit or resolve an incident it did not create, and cannot create or edit a problem. Both incident writes returned HTTP 403.

## Authority membership

Assess on a normal change asks the change's assignment group. Authorize, and the emergency path, ask CAB Approval. A standard change generates no approval row. The probed services were SYN Store DevOps, SYN Fulfillment DevOps, and SYN Platform Ops. SYN Payments DevOps owns no fix-catalog change and was not probed. Change Management was not named on any probe approval row.

The authority user was removed from Change Management and from SYN Payments DevOps. `sn_change_write` then had no `sys_user_has_role` row. The four approval groups grant no roles. Deleting Conditional Script Writer returned HTTP 200 and the membership was present on the next read. That group grants `snc_required_script_writer_permission` only. The seed leaves it in place and does not change its roles.

Direct roles are now `sn_change_read`, `sn_incident_read`, and `sn_problem_read`. `sn_change_read` does not contain `sn_change_write`. It became a direct grant because the inherited copy left with Change Management. The user has no `itil` or `admin`.

After that removal, the authority user's own requested row on a store-normal probe accepted `state=approved` with HTTP 200, and the change moved from Assess to Authorize. The probe change was deleted.

Negative writes, all as this user: problem create 403, problem edit 403, change Table API create 403, change field edits 403 for `implementation_plan`, `backout_plan`, `test_plan`, `risk`, `start_date`, and `end_date`. The Change REST create returned HTTP 400, `Could not create Normal Change Request.`, and left no row. The same shape of request succeeds for the change user.

This is not the case where a group the authority needs still grants write access to changes. E08 still asserts, from `sys_created_by` and `sys_audit`, that this user created no change and wrote no `change_request` field. That scenario did not run.

The other project's four users were only read. `syn.svc.e2e_approver` is in CAB Approval, Change Management, SYN Fulfillment DevOps, SYN Payments DevOps, and SYN Platform Ops. It is not in SYN Store DevOps. The other three are in Conditional Script Writer only.

The role lists are in `docs/DISCOVERY.md`. Architecture §5.2 no longer says this user has no role.

## Reseed

`e2e seed` exited 0. Both doctor runs printed `doctor: ok`. There was no `shared instance warn:` line. `problem.ke_associated` had none since 2026-11-30 17:00:04. Change-seed incidents were `match=164 of 164 new=6`. Outside incident updates were 0. Counts were incidents=101, problems=1, articles=1, changes=0, endpoint 1 definition and 2 operations.

## Gate

`pytest tests/live/test_phase4.py -m live -s` exited 1 in 61.47s. Doctor was ok, with no shared-instance warning. The negative probe passed and printed `authority roles=sn_change_read,sn_incident_read,sn_problem_read`.

E02 opened the checkout problem on the fifth arrival (`key=E2E-PRB-42866cd126560fab`, confidence High, peak 5). The live signals were:

`a=log_rotation_stopped b=log_rotation_stopped c=- d=False fired=a,b decision=confirmed log_rotation_stopped`

The backtest expects `c=log_rotation_stopped` and `fired=a,b,c`. The case line was `class=cmdb_ci_appl service=empty`. The signal check was not loosened. Cleanup then printed `E02 after incidents=101 problems=1 articles=1 changes=0`. No later scenario ran. S01 did not run. The guard was not asked to judge a completed scenario.

The incident user can count `SYN-CHG-` changes (1500, and 1455 in state 3, the same state-3 count as admin) and can read `syn-store-checkout`. A Table API read of `change_request`, including a read with no query, returns HTTP 200 and an empty list. The decision reader was that user, so the closed-change list for signal (c) was empty and the service line was empty. This was not a 403. No role was granted to the incident user.

## Read fix, not yet re-run

Signal (c) is now read as the problem user. Before any new grant, that user read 49 closed `SYN-CHG-` changes on `syn-store-checkout`, five of them with `closed_at` set. `problem_coordinator` already contains `sn_change_read`. The seed also grants that role directly. The same user created a change and edited `implementation_plan`, `backout_plan`, `test_plan`, `risk`, `start_date`, and `end_date`, each HTTP 200. `problem_coordinator` contains `sn_change_write` and `itil`. That role was not removed. The probe rows were deleted. Residue was 0.

The CI service is no longer the assignment group on its changes. `syn-store-checkout` has 12 child relationships and 0 parents. The four service CIs have no relationships. The walk reaches no `cmdb_ci_service`, so the service is the catalog service of the CI. For checkout that is `SYN Online Store`. The month-end freeze names `SYN Payments`. Triage still uses the incident user and does not read changes. The known-error match stays with the incident user.

The signal check was not changed. The gate has not been run again since this read moved.

## Tests before the gate

This repository, after the membership and probe edits:

```
ruff check e2e/accounts.py e2e/probes.py e2e/scenario_e08.py
All checks passed!

pytest -q
77 passed in 24.59s
```

The three sibling offline suites were not re-run. The change repository, `pm-agent-e2e`, and `itscm-451z-agent` were not edited. `config/pins.json` was not edited. `itscm-451z-agent` remains on `e2e-incident` at `a0a0ad3` while the pin still names `c5cc185`.
