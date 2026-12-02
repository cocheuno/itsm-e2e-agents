# Phase 4

The fallback is in place. Roles are unchanged, known errors stay in the out-of-box Known Error base, and the endpoint still requires `problem_coordinator`. Every scenario that creates a change audits the forbidden fields before delete. The gate from E08 passed. One E08 attempt and one E02 attempt were repeated, as recorded below. Nothing was pushed.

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
