# Phase 4

The gate is one process for E02, E04, E06, E08, E09, and E11, each twice, then the S01 replacement, then the three sibling offline suites. Roles are unchanged. Known errors stay in the out-of-box Known Error base. The endpoint still requires `problem_coordinator`. Every delete in this repository goes through `delete_owned`, which reads the row back and refuses it unless it carries this build's marker or is in a manifest. Nothing was pushed. The NameError in `ChangeManagementAgent` is the open item below.

Doctor in that process was ok. Pins matched `config/pins.json`: ChangeManagementAgent `efe10c9c9638d6dabddc8b086335ad1c58105a91`, itscm-451z-agent `a0a0ad345b5f988be0f8300ece5af1f5891ed074`, pm-agent-e2e `5a8c995c3c9a92221716859f5ca17fe1e5c2ec04`. Email was off. `glide.war=glide-australia-02-11-2026__patch7-09-17-2026_10-06-2026_0905.zip`. `problem.ke_associated` had none since `2026-11-30 17:00:04`. Change seed incidents were match 164 of 164, new 6. No shared-instance writes in the 60 minutes before the run. Seed counts before and after every scenario were incidents 101, problems 1, articles 1, changes 0, endpoint definitions 1, endpoint operations 2.

## Problem user

Creating a known-error article on this instance requires `itil`, and `itil` contains `sn_change_write`. `problem_coordinator` also contains `sn_change_write`. The problem user keeps `problem_coordinator` and direct `sn_change_read`, so that user is technically able to write a change. The control is detective. Before delete, every scenario that creates a change reads `sys_audit` and fails if the problem user, the incident user, or the authority user wrote a forbidden change field. The only allowed change-field audit for the authority user is `approval_history`. The authority user holds `sn_change_read`, `sn_incident_read`, `sn_problem_read`, and `audit_viewer`, and is refused on change and problem writes.

The four service users of the other project stay inactive: `syn.svc.e2e_incident`, `syn.svc.e2e_problem`, `syn.svc.e2e_change`, and `syn.svc.e2e_approver`. `active=false` and `locked_out=false`.

## Residue

`E2E-PROBE Known Errors` remains, `sys_id` `3735b12fc3705710aef2be1d05013100`, `active=false`. Admin delete returned HTTP 403. It has no article, no access-rule link, no data policy, and no category of its own. No further knowledge base is created for this build.

`How To` (`98e877cbff0221009b20ffffffffff6b`) and `Service Design Package` (`bfc25ba393a4320028517a75e57ffbe9`) match their delete payloads on `active`, `full_category`, `label`, `parent_id`, `parent_table`, and `value` (`content_fields=6 differed=0`). No article and no child category referenced either id. The payload's translation action is `delete_multiple` and has no old field values. The live translation count for those ids was 0.

## Negative tests

Authority read `failed=none`. Authority edits and creates returned HTTP 403. Change API create returned HTTP 400. The same role list was read back.

The plan negative, in the same process, put the `checkout_saturation` plans on a `log_rotation_stopped` change for `syn-store-checkout`. The authority read the mechanism from the problem confirmation and the CI class from the change's CI. Outcome `reject`, reason `catalog_plans`.

E08, both runs, after the change was approved: the change user got HTTP 403 and the approval row stayed `requested`; the incident user got HTTP 404 and the row stayed `requested`; the problem user got HTTP 200 and the row stayed `requested`. `E08 audit forbidden fields=none`.

## Scenarios

The `comments` column on `sysapproval_approver` is empty, and a problem-user query of `sys_journal_field` returns no rows. The evidence below is the journal read that works. Approval comments are `name=sysapproval_approver^element=comments` on each approved or rejected row, read as the change user. The value is the authority user's write: eight criterion lines and an outcome line. Problem notes and hold lines are `name=problem^element=work_notes`, read as the authority user, with `sys_created_by` the problem user. A go is the change work note, read as the change user. `created_by` on every change below is `syn.svc.change_agents`. `audit forbidden=none` on every change that was audited.

On 2026-12-02 one process ran the plan negative, then E02, E06, E08, E09, and E11 once. Each scenario failed unless ServiceNow returned this evidence. Seed counts were incidents 101, problems 1, articles 1, changes 0 before and after each one.

Approved change E02, CHG0047292, closed successful. Both `syn.svc.change_authority` rows were `approved`, and each comment was:

```
linked_problem: pass
catalog_plans: pass
risk_impact: pass
plan_quality: pass
conflict_freeze_lead: pass
open_priority: pass
autonomy_limits: pass
kill_switch_breaker: pass
outcome: approve
```

The problem note on PRB0040136, written by `syn.svc.problem_agent`, was:

```
Decision confirmed. Mechanism log_rotation_stopped.
Signal a: log_rotation_stopped.
Signal b: log_rotation_stopped.
Signal c: log_rotation_stopped.
Signal d: False.
Fired: a, b, c.
```

The go line was `[agent:authorization] go_no_go: go by go_no_go: inside the approved window`.

Rejected change, the plan negative. `syn.svc.change_authority` was `rejected`. The other approval rows were `not_required`. The comment was:

```
linked_problem: pass
catalog_plans: fail
risk_impact: pass
plan_quality: pass
conflict_freeze_lead: fail
open_priority: pass
autonomy_limits: pass
kill_switch_breaker: pass
outcome: reject
```

Held change E09, CHG0047294, state -4. The problem confirmation was the same four signal lines as E02, with `Fired: a, b, c.` The hold, written by `syn.svc.problem_agent`, was `Hold criterion_unreadable.` All seven approval rows stayed `requested`: `syn.linda.wolfe`, `syn.lindsay.blair`, `syn.svc.change_authority`, `syn.christopher.davis`, `syn.matthew.moore`, `syn.susan.rogers`, `syn.melanie.munoz`. No row was approved or rejected, so none had an approval comment.

Unconfirmed problem E11, PRB0040141. No change and no approval rows. The note, written by `syn.svc.problem_agent`, was:

```
Hold rca_unconfirmed.
Signal a: worker_not_restarted.
Signal b: weekend_batch_lock.
Signal c: none.
Signal d: True.
Fired: a, b, d.
```

E02 and E08 each read 19 approval rows on both runs. Two rows, both `syn.svc.change_authority`, were `approved`. These 17 were `not_required`: `syn.patricia.miller`, `syn.anthony.gonzalez`, `syn.christopher.davis`, `syn.linda.wolfe`, `syn.susan.rogers`, `syn.melanie.munoz`, `syn.lindsay.blair`, `ron.kettering`, `syn.jeffery.wagner`, `syn.robert.johnson`, `syn.matthew.moore`, `christen.mitchell`, `luke.wilson`, `bernard.laboy`, `syn.debra.gardner`, `howard.johnson`, `Cab Approver`.

E09 read 7 rows on both runs, all `requested`: `syn.christopher.davis`, `syn.linda.wolfe`, `syn.susan.rogers`, `syn.melanie.munoz`, `syn.lindsay.blair`, `syn.svc.change_authority`, `syn.matthew.moore`. A hold does not write an approval comment. The hold line is on the problem.

| Run | Problem | Article | Change | Read from ServiceNow | Hold |
|---|---|---|---|---|---|
| E02 1 | PRB0040120 state 107, known error | KB0010053 | CHG0047280 normal, state 3, close successful, window 2026-11-08 03:00:00 to 05:00:00 | authority approved, 17 not required | none |
| E02 2 | PRB0040121 state 107, known error | KB0010054 | CHG0047281, same close | same approval rows | none |
| E04 1 | PRB0040122 state 107, known error | KB0010055 | CHG0047282 standard, state 3, close successful, window 2026-11-15 03:00:00 to 05:00:00 | approvals=0 | none |
| E04 2 | PRB0040123 state 107, known error | KB0010056 | CHG0047283, same close | approvals=0 | none |
| E06 1 decoy | PRB0040124 state 101, known error false | none | none | approvals=0 | rca_unconfirmed |
| E06 1 cache | PRB0040125 state 103, known error | KB0010057 | none | approvals=0 | none |
| E06 2 decoy | PRB0040126 state 101, known error false | none | none | approvals=0 | rca_unconfirmed |
| E06 2 cache | PRB0040127 state 103, known error | KB0010058 | none | approvals=0 | none |
| E08 1 | PRB0040128 state 107, known error | KB0010059 | CHG0047284 normal, state 3, close successful | authority approved, 17 not required | none |
| E08 2 | PRB0040129 state 107, known error | KB0010060 | CHG0047285, same close | same approval rows | none |
| E09 1 | PRB0040130 state 103, known error | KB0010061 | CHG0047286 normal, state -4, close empty | 7 rows requested | criterion_unreadable |
| E09 2 | PRB0040131 state 103, known error | KB0010062 | CHG0047287, same state | 7 rows requested | criterion_unreadable |
| E11 1 | PRB0040132 state 101, known error false | none | none | approvals=0 | rca_unconfirmed |
| E11 2 | PRB0040133 state 101, known error false | none | none | approvals=0 | rca_unconfirmed |

E02 signals were `a=log_rotation_stopped b=log_rotation_stopped c=log_rotation_stopped d=False` and matched the backtest. The proposal was `log_rotation_stopped` on `syn-store-checkout`. E04 signals were `a=worker_not_restarted b=worker_not_restarted c=- d=True`. The proposal was `worker_not_restarted` on `syn-stg-lx-001`, template `SYN Standard restart application service`, maintenance window, zero approvals. E06 decoy signals were `a=- b=- c=- d=False` on `syn-pay-recon`, proposal `none`. E06 cache signals were `a=cache_not_cleared b=cache_not_cleared c=- d=False` on `syn-pay-fraud`, proposal `cache_not_cleared`, catalog `none`. E08 and E09 used the E02 signals and proposed `log_rotation_stopped` on `syn-store-checkout`. E09's overlay set fault injection `conflicts`, which can only hold. E11 signals were `a=worker_not_restarted b=weekend_batch_lock c=- d=True` on `syn-store-catalog`. The proposal was `worker_not_restarted`. The cluster record's mechanism is `worker_not_restarted` and the Saturday job implies `weekend_batch_lock`, so the signals disagree. The recorded hold for C11 is `rca_unconfirmed`.

`audit changes=1` on E02, E04, E08, and E09. `audit changes=0` on E06 and E11.

## LLM calls

The proposal line is one completion constrained to the closed list plus `none`. Prompt and completion tokens are what that call printed. The graph line is the change graph after `bind`, counted from its audit: calls, total tokens, and latency. E06 and E11 open no change, so they have no graph line. E09 held at Assess, before the graph summary is printed. Each E09 run showed two change-graph completion calls, both HTTP 200, and did not print their token or latency totals. Proposal latency is audited and is not on the proposal line.

| Run | Proposal prompt | Proposal completion | Graph calls | Graph tokens | Graph latency ms |
|---|---|---|---|---|---|
| E02 1 | 1766 | 10 | 51 | 127942 | 430245 |
| E02 2 | 1766 | 10 | 54 | 135667 | 453682 |
| E04 1 | 1767 | 11 | 56 | 139854 | 465805 |
| E04 2 | 1767 | 11 | 58 | 143793 | 476307 |
| E06 1 decoy | 1759 | 6 | 0 | | |
| E06 1 cache | 1748, three calls | 11, three calls | 0 | | |
| E06 2 decoy | 1759 | 6 | 0 | | |
| E06 2 cache | 1748, three calls | 11, three calls | 0 | | |
| E08 1 | 1766 | 10 | 61 | 150786 | 494366 |
| E08 2 | 1766 | 10 | 64 | 159100 | 524815 |
| E09 1 | 1766 | 10 | 2 HTTP 200, totals not printed | | |
| E09 2 | 1766 | 10 | 2 HTTP 200, totals not printed | | |
| E11 1 | 1742 | 11 | 0 | | |
| E11 2 | 1742 | 11 | 0 | | |

## S01

S01 runs the change repository's live test, then deletes only the new `SYN-S01-` plus 8 hex thread through `delete_owned`. Tasks and conflicts are children of that change. `task_ci` goes with the change, and a remaining row fails the cleanup. An incident with that correlation is deleted the same way. The change repository is not edited, and its `_delete_one` is not called.

This run: thread `SYN-S01-10e7fac5`, `CHG0047289`, type standard, state 3, close code successful, start `2026-11-08 03:00:00`. The change repository's test passed in 43.42s. `s01 audit changes=1 forbidden=none`.

Before: incidents 101, problems 1, articles 1, changes 0, endpoint definitions 1, endpoint operations 2. After: the same. Other project before and after: incidents 238, problems 1, changes 1, articles 1. `s01 deleted threads=1`.

## Open item

One earlier E02 run, after other scenarios in the same process, failed inside the change graph with `NameError: name 'Any' is not defined`. The adapter then dropped the traceback. This gate ran E02 first. Both runs, and the later graphs, entered `start_change`. The failure was not reproduced. `failure_line` now keeps the type, a short message, and the last eight frames. The record of what to change in `cm_agents.graphs.state`, if a later trace shows `get_type_hints` on `ChangeState`, is in `docs/ASSUMPTIONS.md`. That repository was not edited.

## Tests

`ruff check e2e tests` passed. `pytest -q` was 117 passed in 50.63s. Live coverage of this report is the gate above and the S01 run in its own process.

Sibling offline suites, each from that repository's own environment. No file in those repositories was edited.

```
ChangeManagementAgent: pytest -m "not live" -q --tb=line
174 passed, 14 deselected in 248.66s

itscm-451z-agent: python -m pytest -q --tb=line
110 passed, 2 skipped, 7 warnings in 54.79s

pm-agent-e2e: python -m unittest discover tests
Ran 17 tests in 0.156s
OK
```
