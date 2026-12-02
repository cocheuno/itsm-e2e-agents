# Phase 4

The gate is still stopped. This continuation changed the change-field assertion and probed a private knowledge base. The incident user could not read that base's article once can-read was limited to roles that user already holds, so the base was not adopted. Roles were not changed. The reseed, E08, and the rest of the gate did not run. Nothing was pushed.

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

The out-of-box Known Error base was not modified. A base titled `E2E-PROBE Known Errors` was created. The platform linked can-read `Any User`, a broad can-contribute rule, guest cannot-read and cannot-contribute, a data policy, and 32 categories. Those creates produced customer updates.

With `Any User` still linked, a throwaway user holding `sn_problem_write` and `sn_change_read`, and not `problem_coordinator` or `itil`, created an article with `source` and `cmdb_ci` and published it. HTTP 200, `workflow_state=published`. The incident user saw it on the known-error query. The authority user read it. The primary article field stayed empty.

After `Any User` was removed, can-read named the roles those two users already hold (`problem_task_analyst`, `sn_incident_write`, `sn_change_read`, `sn_incident_read`, `sn_problem_read`, `audit_viewer`) and can-contribute named `sn_problem_write`. Create and publish still returned HTTP 200. The incident user's query returned only the seeded article. That is the failed step. The base was not adopted. No role was changed. The endpoint still requires `problem_coordinator`.

Delete of the base returned HTTP 403. The ACL description is `Nobody can delete knowledge bases`. The base was set inactive and is still on the instance, with its 32 categories and no probe article. The 35 customer-update rows whose target contained `E2E-PROBE` were deleted. No customer-update category was added.

The four users of the other project stay inactive.

## This continuation's tests

`ruff check e2e tests` passed. `pytest -q` was 93 passed and 1 failed. The failure is `test_live_checkouts_match_pins`: the ChangeManagementAgent checkout is not the commit named in `config/pins.json`. This continuation did not change that repository or the pin. The live gate was not run.
