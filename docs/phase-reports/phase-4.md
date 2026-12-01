# Phase 4

The Phase 4 gate stopped before any scenario. `pytest tests/live/test_phase4.py -m live` exited 1. The first attempt took 37.82s. The rerun, after the approval-read check was corrected, took 16.61s. No E02, E04, E06, E08, E09, or E11 run was started. S01 was not started. Nothing was pushed. This commit is local on `grok-build`.

## Why it stopped

The authority user can create an incident. The negative probe posts a row with correlation `E2E-PROBE-role` and requires HTTP 401 or 403. The Table API returned HTTP 200. The probe deleted that row before it returned. A later count of that correlation on incident, problem, and change_request was 0.

The active incident-create script sets `answer = true` unless the record is an accepted major incident. The user does not have `itil`, `admin`, or `sn_incident_write`. The create is allowed because the user is authenticated. This phase did not change that ACL.

The same probe stops on the first successful create, so it did not try to create a problem or a change, and it did not try to edit the seeded problem. Change Management already grants `change_manager`, and that role contains `sn_change_write`. `inherited` is true. This phase did not grant `sn_change_write`. The change-create ACL names that role. Removing the group would remove the membership Phase 3 uses to approve, so it was left in place.

The gate was not run again.

## What the two attempts showed

Both attempts ran `e2e doctor` before the role probe. Both printed `doctor: ok`. `problem.ke_associated` had none since 2026-11-30 17:00:04. Change-seed incidents were `match=164 of 164 new=6`. The shared-instance line was `shared instance: no writes by the other project in the last 60 minutes`. There was no `shared instance warn:` line. Email was off. The change seed was `SYN-CHG-=1500 SYN-INC-=164 syn-ci=296`.

After the failed probe, the end-to-end counts were incidents=101, problems=1, articles=1, changes=0, endpoint 1 definition and 2 operations.

The first attempt reported `authority read failed=approval,problem,problem_journal,incident`. A direct `sn_change_read` grant did not shrink that set and was removed. `sn_incident_read` shrank it and was kept. `sn_problem_read` shrank it and was kept. A direct `cmdb_read` grant did not shrink what remained and was removed. The approval failure was the first `SYN-CHG-` change, which has no approval rows. A read of `sysapproval_approver` for requested, approved, or rejected rows returns rows.

The second attempt reported `authority read failed=none` and `authority roles=sn_incident_read,sn_problem_read`, then `authority create incident status=200`.

`AUTHORITY_ROLES` in `e2e/accounts.py` is those two role names. Group membership alone was not enough to read the problem, its work notes, or an `E2E-INC-` incident.

## What did not run

No scenario ran, so there is no ServiceNow read-back of approval rows, authority comments, or hold notes. No root-cause call and no change-graph call were made. Token counts are none. The outside-update guard was not asked to judge a scenario. S01 was not run. The three sibling offline suites were not re-run.

The change repository is clean at `811e8fd`. `pm-agent-e2e` is clean on `e2e` at `5a8c995`. `itscm-451z-agent` is clean on `e2e-incident` at `a0a0ad3`. `config/pins.json` still names `c5cc185` for that incident repository. Neither the pin file nor that repository was edited.

## What this commit contains

The authorities are in the tree and were not exercised on a live scenario.

- Root cause is confirmed only from the closed list, with two signal types, one of them not the text signal, and no disagreeing signal. Otherwise the problem is held `rca_unconfirmed` before any article or change.
- The change authority re-reads ServiceNow. It approves only when all eight criteria pass. A failed criterion rejects. An unreadable criterion holds. The comment is code and lists each criterion. There is no model call in the authority.
- Plan quality is the risk agent's `[agent:risk] scored:` work note. Four of four is `plan_quality_failed_check` with `0 checklist items failed` and all nine factor names present. A missing note holds.
- The service key is the single assignment group on that CI's changes. `config/policy.yaml` names the month-end freeze service `SYN Payments DevOps`, which is that group name. The cap and breaker ledger is rebuilt from ServiceNow on each decision.
- Go or no-go uses the rule name `go_no_go`. The simulated clock it sends is the approved start plus 30 minutes.
- E04 requests the tier-1 window Saturday 2026-11-14 22:00 Eastern through Sunday 00:00 Eastern. The catalog service for `syn-stg-lx-001` is SYN Online Store. That window was checked offline with `inside_maintenance` and was not run live.
- Decisions ignore empty correlation and the other project's `SYN-E2E-2026` records. An approval is written only for a change whose correlation is this build's thread id.

## Tests

This repository, after the probe fix:

```
ruff check .
All checks passed!

pytest -q
77 passed in 24.79s
```
