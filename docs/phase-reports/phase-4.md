# Phase 4

This review is not a pass. One process ran the gate from E02. E02, E04, E06, E08, E09, and E11 each passed twice. S01 closed its standard change and then failed in cleanup. That scenario was not run again. The sibling suites were not started. Nothing was pushed.

The earlier fallback is still in place. Roles are unchanged, known errors stay in the out-of-box Known Error base, and the endpoint still requires `problem_coordinator`. Every scenario that creates a change audits the forbidden fields before delete. The gate from E08 passed. One E08 attempt and one E02 attempt were repeated, as recorded below.

## This review

The plan check, the note author, the proposal prompt, the closed-list reply, the delete helper, and the fault injection are in this repository. `ChangeManagementAgent` was not edited. Architecture §5.3 now says criterion 2 is the catalog entry for this case's mechanism and CI class, and that the only fault injection is `conflicts`, which can only make the outcome more conservative.

### Plan check

`plans_result` passes only when the change's three plan fields equal a catalog row for the mechanism on the problem confirmation and the CI class of the change's CI. Both are read from ServiceNow. An empty mechanism or class is unreadable. A row for a different mechanism or class fails. `log_rotation_stopped` with `cmdb_ci_appl` has two catalog rows, and either row of that pair passes. The live negative, in this same process, copied the `checkout_saturation` plans onto a `log_rotation_stopped` change for `syn-store-checkout`. It printed `plan negative outcome=reject reason=catalog_plans`.

### Who wrote the evidence

For every journal row the authority uses, `sys_created_by` has to be the expected user. `Decision confirmed. Mechanism ...` counts only from the problem user. `[agent:risk] scored:` and `simulated now` count only from the change user. The same text from another user is ignored. A confirmation from anyone else fails `linked_problem`. A risk note or a clock note from anyone else leaves `plan_quality` or the clock unreadable. A missing journal is unreadable.

This build does not copy an incident's short description, description, or work notes onto the problem or the change. The one problem work note that names an incident is `E2E-HISTORY` plus the incident number and the correlation id, written by the problem user. That is its own journal entry. It does not match the decision line, the risk prefix, or the clock line, so the authority does not accept it as any of those. Incident prose in the same journal entry as a decision line makes `accepted_confirmation` return empty, and `linked_problem` fails. The unit example is `LOGS[0]` alone and the same prose on the decision entry. A separate history entry does not erase a real confirmation.

### Model proposal

The prompt lists each closed-list mechanism with a one-line description. It does not include the signal-(a) clue phrases, the signal letters, or phrase-hit counts. The reply is a JSON schema constrained to those ids plus `none`. Code accepts only that. An invalid reply is retried once, and both attempts are written to the audit log. A second invalid reply holds `rca_unconfirmed`. An HTTP failure is raised and is not retried. A 200 body that is not usable JSON is an invalid reply and is retried once. `none` is valid and is not retried. This gate's replies were all a closed-list id or `none`, so the live retry was not used.

E02 proposed `log_rotation_stopped` for `syn-store-checkout` on both runs. That is the confirmed mechanism. Both runs closed a normal change `successful`. The authority user approved. Other approval rows were not required.

The decoy, E06 D08 on `syn-pay-recon`, proposed `none` on both runs. Signals were `a=- b=- c=- d=False`. Both held `rca_unconfirmed` at problem state 101, with no known error and no change. Problems `PRB0040124` and `PRB0040126`.

The disagreeing cluster, E11 C11 on `syn-store-catalog`, proposed `worker_not_restarted` on both runs. Signals were `a=worker_not_restarted b=weekend_batch_lock c=- d=True`. The cluster record's mechanism is `worker_not_restarted`. The Saturday job on that CI implies `weekend_batch_lock`, so the signals do not agree. The recorded hold for C11 is `rca_unconfirmed`. Both runs held there at state 101, with no known error and no change. Problems `PRB0040132` and `PRB0040133`.

The no-catalog cluster, E06 C06 on `syn-pay-fraud`, proposed `cache_not_cleared` three times in each run. `case catalog=none` each time. The known error was published and no change was opened. Run 1 was problem `PRB0040125`, article `KB0010057`. Run 2 was problem `PRB0040127`, article `KB0010058`. `audit changes=0` on both E06 runs and both E11 runs.

### NameError

The earlier in-process E02 failure was `name 'Any' is not defined` inside the change graph. The adapter at that time printed the type and dropped the traceback. A scan of `ChangeManagementAgent` found no runtime use of the name `Any` outside annotations, and every module that names `Any` imports it from `typing`. `bind_change_repo` does not touch that name. This gate ran E02 first. Both runs entered the graph and closed. Later `start_change` calls in E04, E08, E09, and S01 also entered the graph. The order-dependent failure did not return, so there is still no frame to name a line. `failure_line` now keeps the type, a short message, and the last eight frames, with each path cut to its last three parts, and the caller raises `WorldError("change graph failed")` from the original exception. No file in `ChangeManagementAgent` was edited. If a later frame is `get_type_hints` on `ChangeState`, the change to make there is to keep `Any` in `cm_agents.graphs.state` at runtime, or to drop `from __future__ import annotations` on that class so the annotation cannot lose the name. That edit was not made.

### Deletes and the two categories

Every delete in this repository goes through `delete_owned`. The caller passes sys_ids. The helper reads each row again and refuses unless the row carries `e2e-`, `syn-e2e`, `syne2e`, or `u_syn_e2e`, its sys_id is in a manifest, or its `correlation_id` is exactly `SYN-S01-` plus 8 hex digits. That last form is this build's S01 thread. Text in another field that mentions the thread is not enough, and `SYN-PROBE` is not enough. A child with no marker of its own is deleted only when the parent was read again, the parent is owned, and the child points at that parent. `CheckingClient.delete_record` raises `delete must use delete_owned` before any HTTP delete. A query field is confirmed in `sys_dictionary` for that table, including ancestors, and a missing field fails. The practice users get HTTP 403 on `sys_dictionary`, so the admin loads it once per process. The load is keyset pagination on `sys_id`. A page that does not advance fails the load. The change graph's own client is not wrapped.

The first launch of this gate died in `doctor`, before any scenario, because `^ORDERBYDESC` was parsed as `^OR`. That is not a scenario result. The parser now treats `^ORDERBY` as an order term. The gate was started once more. That second process is the result in this section. It loaded `dictionary tables=6584 columns=170440 source_tables=6584 source_columns=151436`.

`How To` (`98e877cbff0221009b20ffffffffff6b`) and `Service Design Package` (`bfc25ba393a4320028517a75e57ffbe9`) were compared with their delete payloads. The content fields are `active`, `full_category`, `label`, `parent_id`, `parent_table`, and `value`. Both printed `content_fields=6 differed=0 restored_fields=0`. No `kb_knowledge` row and no child category referenced either id, so no reference was restored and none was overwritten. The payload's `sys_translated_text` action is `delete_multiple` and does not include the old field values, so those translation rows cannot be rebuilt from the payload. The live count of translations for those ids was 0.

S01's cleanup still called `ChangeManagementAgent`'s `_delete_one` and `_delete_change_children`. Those call `delete_record` on the client. The checking client refused, which is the line `delete must use delete_owned`. The change repository's S01 test had already passed: `CHG0047288`, thread `SYN-S01-eed18074`, type standard, state 3, close code successful, start `2026-11-08 03:00:00`. `s01_gate.main()` then returned 1. After-counts were not printed. The scenario was not run again. The cleanup in this repository now calls `delete_owned_change` and `delete_owned`. After the gate, that helper removed the leftover thread. The audit on that change was `changes=1 forbidden=none`. A following read was HTTP 404, with change tasks, `task_ci`, conflicts, and incidents left at 0.

### Fault injection

`evaluate` takes `fault_injection`. The only value that changes a result is `conflicts`, and only a scenario policy overlay can set it. E09 sets that overlay. It forces the conflict criterion unreadable, which can only hold. `pass`, `approve`, and an empty string do not force a pass. Each of the eight criteria returns unreadable when its own evidence is missing, and the outcome is then hold `criterion_unreadable`. Both E09 runs held there. The changes stayed Assess, state `-4`, close empty, `created_by` the change user. Approval rows stayed `requested`. Run 1 was `PRB0040130`, `KB0010061`, `CHG0047286`. Run 2 was `PRB0040131`, `KB0010062`, `CHG0047287`. `audit changes=1` and the counts returned to the seed. Scenario cleanup had already removed those two changes before S01.

### Gate

Doctor was ok. Pins matched. Email was off. `glide.war=glide-australia-02-11-2026__patch7-09-17-2026_10-06-2026_0905.zip`. `problem.ke_associated` had none since `2026-11-30 17:00:04`. Change seed incidents were `match=164 of 164 new=6`. No shared-instance writes in the last 60 minutes. Authority read `failed=none`. Authority edits and creates were HTTP 403, and the Change API create was HTTP 400. Roles stayed `sn_change_read`, `sn_incident_read`, `sn_problem_read`, `audit_viewer`.

E02 run 1: `PRB0040120`, `KB0010053`, `CHG0047280`, normal, state 3, close successful, problem state 107. Signals matched the backtest. Window `2026-11-08 03:00:00` to `2026-11-08 05:00:00`. `audit changes=1 forbidden=none`. Counts returned to 101, 1, 1, 0.

E02 run 2: `PRB0040121`, `KB0010054`, `CHG0047281`, the same outcome. `audit changes=1`.

E04 run 1: proposed `worker_not_restarted` on `syn-stg-lx-001`. `PRB0040122`, `KB0010055`, `CHG0047282`, standard, state 3, close successful, approvals 0. `audit changes=1`.

E04 run 2: `PRB0040123`, `KB0010056`, `CHG0047283`, the same outcome. `audit changes=1`.

E08 run 1: `PRB0040128`, `KB0010059`, `CHG0047284`, normal, state 3, close successful, `created_by` the change user. The authority user approved. Negative probes stayed `requested`: change HTTP 403, incident HTTP 404, problem HTTP 200. `audit changes=1`.

E08 run 2: `PRB0040129`, `KB0010060`, `CHG0047285`, the same outcome. `audit changes=1`.

E06 and E11 are in the proposal section. E09 is in the fault section. Each of those returned the seed counts. S01 is the stop, above. Pytest reported `1 failed in 1699.62s`.

### Tests

`ruff check e2e tests` passed. `pytest -q` was 117 passed in 38.40s. That run is the unit suite only. The live gate is the S01 failure above. The three sibling offline suites were not run. `ChangeManagementAgent`, `pm-agent-e2e`, and `itscm-451z-agent` were not edited.

## Roles

No role was modified, and the problem-state endpoint still requires `problem_coordinator`.

`sn_problem_write` directly contains `email_composer`, `sn_nb_action.next_best_action_user`, `sn_problem_read`, and `template_editor`. It does not contain `sn_change_write` or `itil`. On a throwaway user, without `problem_coordinator`, that role plus direct `sn_change_read` did the problem writes, the incident parent, the CMDB reads, and the closed-change read. It did not create a known-error article. Adding `knowledge` did not. Adding `problem_task_analyst` did not. The Known Error can-contribute criteria is `Users with 'itil' role`, and `itil` contains `sn_change_write`. Creating a known-error article is the operation that forces `itil`.

The problem user still holds `problem_coordinator` and direct `sn_change_read`, and can still write a change. Those change-write calls were not run again.

`syn.svc.incident_agent` is active. Direct roles are `problem_task_analyst` and `sn_incident_write`. Inherited roles include `sn_incident_read` and `cmdb_read`. Not held: `itil`, `sn_change_read`, `sn_change_write`, `sn_problem_write`, `problem_coordinator`. Effect probes, marker `E2E-PROBE-practice`, residue 0: problem edit HTTP 403, problem create HTTP 403, change edit HTTP 404, Table API change create HTTP 403, Change REST create HTTP 400. None of those stuck. The incident user cannot write a problem or a change.

`syn.svc.change_agents` is active. Direct roles are `audit_viewer`, `sn_change_write`, and `sn_incident_write`. Inherited roles include `sn_change_read` and `sn_incident_read`. Not held: `itil`, `sn_problem_write`, `problem_coordinator`. Problem edit HTTP 404 and problem create HTTP 403, neither stuck. Change edit, Table API create, and Change REST create all stuck, which is this user's practice. An approval row stayed `requested` after HTTP 403, with the approver unchanged and no new audited field. The change user cannot write a problem or an approval row.

## Approval negatives

A refused write on this PDI can return HTTP 200 and change nothing. E08 waits five seconds, then passes when the approval row is still `requested`, the approver is unchanged, and `sys_audit` shows no new state change by that user. `sys_mod_count` and `sys_updated_on` alone are not a change.

The first continuation E08 printed:

- change user HTTP 403, state `requested`
- incident user HTTP 404, state `requested`
- problem user HTTP 200, state `requested`

The probe did not raise. The 200 with no effect is a pass.

## Audit

The stopped run failed because the authority user had written `approval_history`. A later probe, below, showed that this is the only change field the platform writes under that user's name when the approval row is decided. The assertion now allows that field for the authority user and fails the forbidden content fields for the authority, problem, and incident users. The same check still covers every change this run created, before the delete. Approval rows on `sysapproval_approver` are not that check. The cap is 40.

The change closed successful. Problem `PRB0040100`, article `KB0010040`, problem state 107. Signals were `a=log_rotation_stopped b=log_rotation_stopped c=log_rotation_stopped d=False`, and the case line was `class=cmdb_ci_appl service=SYN Online Store`. The audit then raised `authority wrote change fields approval_history`. That field is on the change. Cleanup still deleted the run and returned to incidents=101, problems=1, articles=1, changes=0. At that stop the assertion was left unchanged and the run was not repeated. The allow-list in this section is the later change.

## Other project's users

Before they were set inactive, all four were `active=true` and `locked_out=false`.

| User | Direct roles | Groups |
|---|---|---|
| `syn.svc.e2e_incident` | `itil` | Conditional Script Writer |
| `syn.svc.e2e_problem` | `itil`, `problem_coordinator` | Conditional Script Writer |
| `syn.svc.e2e_change` | `audit_viewer`, `sn_change_write`, `sn_incident_write` | Conditional Script Writer |
| `syn.svc.e2e_approver` | `approver_user` | CAB Approval, Change Management, Conditional Script Writer, SYN Fulfillment DevOps, SYN Payments DevOps, SYN Platform Ops |

`syn.svc.e2e_approver` also inherited `change_manager` and `sn_change_write`. Only `active` was set to false. The platform set `locked_out` true and removed Conditional Script Writer. `locked_out` was set back to false. A re-add of that group returned HTTP 201 with an empty body and did not stay. Business rule `Contextual Writer Group Management` removes inactive users from that group. Direct roles were not changed. The approver's other five groups stayed.

Confirmed: all four are `active=false` and `locked_out=false`, with the direct roles above. The incident, problem, and change users have no groups. The approver remains in CAB Approval, Change Management, SYN Fulfillment DevOps, SYN Payments DevOps, and SYN Platform Ops.

## Earlier passes

Those runs are the previous gate, not this continuation. E02, E04, and E06 each passed twice. Seeded counts were incidents=101, problems=1, articles=1, changes=0 before and after each. E02 signals matched the backtest. E04 was the standard template with zero approval rows. E06 held the decoy `rca_unconfirmed` and published the cache known error without a change.

## Pins and seed

`config/pins.json` now names `itscm-451z-agent` at `a0a0ad345b5f988be0f8300ece5af1f5891ed074`, the `e2e-incident` commit this build imports. A pin that differs from the checkout fails `e2e doctor`. An ancestor of HEAD is not a match. The other two pins were already the checkouts. Doctor printed `pins: match`.

The reseed printed `outside incident updates=0`, `seed: incidents=101 problems=1 articles=1 changes=0`, `change seed incidents: match=164 of 164 new=6`, and `doctor: ok`. There was no `shared instance warn:` line. `problem.ke_associated` had none since `2026-11-30 17:00:04`.

## Gate

Doctor before the continuation was ok, with the same match line and no shared-instance warning. The authority probe printed `authority roles=sn_change_read,sn_incident_read,sn_problem_read,audit_viewer`. Authority writes stayed refused.

E08 ran once. The order for the unrun scenarios was two of E08, two of E09, two of E11, then S01, the three sibling offline suites, then E02 once. It stopped on the audit above. E09, E11, S01, the sibling suites, and the extra E02 did not start.

## Tests

This repository, after the audit and pin changes:

```
ruff check e2e tests
All checks passed!

pytest -q
89 passed in 77.20s
```

The three sibling offline suites were not run. `ChangeManagementAgent`, `pm-agent-e2e`, and `itscm-451z-agent` were not edited.

## Private knowledge base

The out-of-box Known Error base was not modified. A base titled `E2E-PROBE Known Errors` was created. The platform linked can-read `Any User`, a broad can-contribute rule, guest cannot-read and cannot-contribute, and a data policy. Those creates produced customer updates. The figure of 32 categories was every `kb_category` row. That table has no knowledge-base field.

With `Any User` still linked, a throwaway user holding `sn_problem_write` and `sn_change_read`, and not `problem_coordinator` or `itil`, created an article with `source` and `cmdb_ci` and published it. HTTP 200, `workflow_state=published`. The incident user saw it on the known-error query. The authority user read it. The primary article field stayed empty.

After `Any User` was removed, can-read named the roles those two users already hold (`problem_task_analyst`, `sn_incident_write`, `sn_change_read`, `sn_incident_read`, `sn_problem_read`, `audit_viewer`) and can-contribute named `sn_problem_write`. Create and publish still returned HTTP 200. The incident user's query returned only the seeded article. That is the failed step. The base was not adopted. No role was changed. The endpoint still requires `problem_coordinator`.

Delete of the base returned HTTP 403. The ACL description is `Nobody can delete knowledge bases`. The base was set inactive. It is `sys_id` `3735b12fc3705710aef2be1d05013100`. It has no article, no access rule, no data policy, and no category of its own. A bad category query deleted `How To` and `Service Design Package`. Both were restored with their original sys_ids. The 35 customer-update rows whose target contained `E2E-PROBE` were deleted. Earlier phases left such rows in place. No customer-update category was added.

The four users of the other project stay inactive.

## Fallback

Creating a known-error article requires `itil` on this instance, and `itil` contains `sn_change_write`, so the problem user is technically able to write a change. The control is detective. The authority user holds only read roles and is refused on change and problem writes. The separate knowledge base was not adopted. The same words are in `docs/ASSUMPTIONS.md` and in architecture §5.2.

`run_cleaned` already called E02's cleanup, and that cleanup already calls `audit_scenario_changes`. E04, E06, E08, E09, and E11 use `run_cleaned`. E08 also checks the one change before cleanup. S01 checks its own thread before delete. Phase 5 modules are not in the tree. A unit test fails if one of them is added without `run_cleaned` or `audit_scenario_changes`.

The files that differ between ChangeManagementAgent `811e8fd` and `efe10c9` are `docs/END_TO_END_PROJECT_SUMMARY.md` and `docs/architecture/CASE_VIEWER_DESIGN.md`. The pin is now `efe10c9c9638d6dabddc8b086335ad1c58105a91`.

## Probe residue

`E2E-PROBE Known Errors` remains, `sys_id` `3735b12fc3705710aef2be1d05013100`, `active=false`. Admin delete returned HTTP 403. It has no article, no access-rule link, no data policy, and no category whose parent is that base. `kb_category` has no `kb_knowledge_base` field, so an earlier count of 32 was every category on the instance. A query on that missing field returned those rows unfiltered and deleted `How To` and `Service Design Package`. Both were inserted again with their original sys_ids, and the category count returned to 32. That insert wrote no `sys_update_xml`. The 35 `sys_update_xml` rows whose target contained `E2E-PROBE` were deleted. Earlier phases left their update rows in place. `nameLIKEE2E-PROBE` is now 0. The out-of-box Known Error base still has one can-read link.

## Gate

Reseed printed `outside incident updates=0`, `seed: incidents=101 problems=1 articles=1 changes=0`, and `doctor: ok`. Pins matched. `problem.ke_associated` had none since `2026-11-30 17:00:04`.

The first E08 attempt held `rca_unconfirmed` because the model reply was not a closed-list mechanism id. No change was created. Counts returned to the seed. The recorded run is the next one.

E08 passed twice. Each run closed a normal change, `close_code=successful`, `created_by` the change user, with the authority user's approval rows `approved`. `E08 audit forbidden fields=none` and `audit changes=1 forbidden=none`. Counts were the seed before and after.

E09 passed twice. Each run held `criterion_unreadable` while the change was still Assess, and `audit changes=1 forbidden=none`.

E11 passed twice. Each run held `rca_unconfirmed` with no change, and `audit changes=0 forbidden=none`.

S01 passed. The standard change closed `successful` with start `2026-11-08 03:00:00`. `s01 audit changes=1 forbidden=none`. End-to-end counts were unchanged. The other project's counts stayed incidents 238, problems 1, changes 1, articles 1.

The E02 attempt inside that same process failed before a change existed: `change graph status=none type=NameError name 'Any' is not defined`. Counts returned to the seed. A separate E02 run then passed. Signals matched the backtest, the normal change closed `successful`, and `audit changes=1 forbidden=none`.

E04 passed. The standard template closed `successful` with zero approval rows, and `audit changes=1 forbidden=none`.

E06 passed. The decoy held `rca_unconfirmed`. The cache known error was published with no change, and `audit changes=0 forbidden=none`.

## Tests

`ruff check e2e tests` passed. `pytest -q` was 95 passed.

Sibling offline suites, from each repository's own environment:

```
ChangeManagementAgent: pytest -m "not live" -q --tb=line
174 passed, 14 deselected in 69.61s

itscm-451z-agent: python -m pytest -q --tb=line
110 passed, 2 skipped, 7 warnings in 18.06s

pm-agent-e2e: python -m unittest discover tests
Ran 17 tests in 0.061s
OK
```

No file in those three repositories was edited.
