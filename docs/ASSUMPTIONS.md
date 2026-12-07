# Assumptions

Phase 0 recorded these on this PDI. Later phases use them until a newer probe replaces them.

## Settings

The orchestrator reads thirteen names from `.env`: `SN_INSTANCE_URL`, `SN_ADMIN_USER`, `SN_ADMIN_PASSWORD`, `SN_AGENT_USER`, `SN_AGENT_PASSWORD`, `SN_INCIDENT_USER`, `SN_INCIDENT_PASSWORD`, `SN_PROBLEM_USER`, `SN_PROBLEM_PASSWORD`, `SN_AUTHORITY_USER`, `SN_AUTHORITY_PASSWORD`, `XAI_API_KEY`, and `XAI_MODEL`. Values are not committed and are not logged. The instance URL must match `^https://dev\d+\.service-now\.com$`.

## Interpreter and pins

`uv` selected CPython 3.13.2 for this repository. `requires-python` stays `>=3.12`. The three sibling checkouts are pinned in `config/pins.json` because a uv path source does not pin a commit. `e2e doctor` fails when a checkout differs. The imported ChangeManagementAgent commit is `cfcf987165ed7109f30d6d105a1b0cf29be59c60`. It is `efe10c9` plus the classroom viewer fast-forward `e720eda` and the reclaimed-instance discovery note. `811e8fd` is later than the architecture's `9450f95`.

## Where the fork lives

The master prompt's pm-agent sibling is `../pm-agent-e2e`. Its origin is `https://github.com/cocheuno/pm-agent.git`. Work stays on the local branch `e2e`. `../pm-agent` is not used. `evebrin/pm-agent` is not a push remote.

## Cross-repository layout

Phase 0 depends on `cm-agents` by path: `../ChangeManagementAgent`. Phase 2 adds `../itscm-451z-agent` after that repository is packaged on `e2e-incident`. Phase 3 adds `../pm-agent-e2e` after a minimal `pyproject.toml` lands on `e2e`. No absolute paths.

## The one approved instance change

The Scripted REST endpoint in `e2e/state_api.py` is the one approved instance change. It evaluates the problem state model, requires `problem_coordinator` for a move, and writes only `cause_notes`, `workaround`, `fix_notes`, `close_notes`, `resolution_code`, and `assigned_to`. It accepts `correlation_id` or `short_description` values that start with `E2E-`. It refuses every other record, including `PMSYNTH`.

The known-error cutoff was set from two labelled pairs before any live tick. The same-CI condition does most of the work.

Do not run a `cm-agents` scenario while an end-to-end scenario is in progress, because its clean-up would delete that scenario's change.

Phase 0 installed it as admin for the probe and removed it before the phase ended. From Phase 1, `e2e seed` installs it, records it in the manifest and the config history, and `e2e teardown` removes it.

The probe installed both operations because writing `problem_state` did not reach Closed. `move` walked a `SYN-E2E-PROBE` problem through 102, 103, 104, 106, and 107. `publish_article` published one tagged Known Error article. The residue queries then showed `sys_ws_definition` 0 for `service_id=syne2e_problem_state` and `sys_ws_operation` 0 for `web_service_definition.service_id=syne2e_problem_state`.

## Role sets from the probes

Grants were added one role at a time. `snc_basic_auth_api_access` is reserved for a probe user who cannot log in. That role was not needed. `admin` was not granted. `sn_change_write` was not granted.

- Incident create succeeded with no direct role.
- On an incident this user did not create, category, assignment group, parent, and a comment stuck with no role. Impact and urgency did not both stick until `sn_incident_write`. Work notes then stuck with that same role. `itil` was not required.
- Resolve with close code `Known error` returned HTTP 403 for the incident user and for admin. The business rule is `Check if Known error article required`. The same user, still with only `sn_incident_write`, resolved the incident to state `6` with close code `Solution provided`.
- Reading the published known-error article and the problem it points at needed one more role. `problem_task_analyst` is that role. `itil` was not added. The tick uses the incident user for those reads. Admin is not used at run time.
- Problem create, `incident.parent`, `problem.rfc`, known error, `primary_known_error_article`, and the incident link (parent plus a work note) succeeded with `problem_coordinator`. `itil` was not added.
- Table API article publish returned HTTP 200 and stayed `draft`, so `knowledge`, `sn_km_contribute`, and `knowledge_admin` were not added. `publish_article` published the tagged article with `problem_coordinator` only.
- Creating a known-error article requires `itil` on this instance, and `itil` contains `sn_change_write`, so the problem user is technically able to write a change. That user keeps `problem_coordinator` and direct `sn_change_read`. `problem_coordinator` contains `sn_change_write`. Known errors stay in the out-of-box Known Error knowledge base. The endpoint still requires `problem_coordinator`.
- The control is detective, not preventive: every scenario that creates a change asserts from `sys_audit` that the problem user, the incident user, and the authority user wrote none of the forbidden fields. The authority user may have `approval_history` only. That journal is the platform's record of the approval, and the evidence is in `docs/DISCOVERY.md`.
- The authority user is prevented outright: it holds only read roles and is refused on change and problem writes.
- A separate knowledge base was tried and rejected. It failed the incident user's read once can-read was limited to roles that user already holds, it produced platform-created records, and it cannot be deleted. The leftover base is recorded in `docs/DISCOVERY.md`. No further knowledge base will be created for this build.
- The authority probe counted direct roles only (`direct_role_count=0`, `inherited=false`) and `web_service_access_only=true`. The probe inserted Change Management and CAB Approval. The membership read-back also listed Conditional Script Writer. `approver_user` and `itil` were not added. Change Management granted `change_manager`, which contains `sn_change_write`. That membership was later removed. The current direct roles and groups are in `docs/DISCOVERY.md`.

## Problem state

`problem.state` has no `sys_dictionary` row. `task.state` is an integer and is not read-only. `problem.problem_state` exists on `problem`: integer, active, not read-only.

The Table API `state` walk is **partial**. New to Assess stuck when `assigned_to` was in the same write. Assess to Root Cause Analysis returned HTTP 200 and read back 102.

Writing `problem_state` instead of `state` had the same result. New to Assess read back state 102 and `problem_state` 102. Assess to Root Cause Analysis returned HTTP 200 with state 102 and `problem_state` 102, including a retry that sent `assigned_to`, `cause_notes`, `fix_notes`, `close_notes`, and `resolution_code`. That walk is **failed**. It is why both endpoint operations were installed for the probe.

`problem.resolution_code` is read-only through the Table API. The endpoint's allow-list still sets it. The move from Fix in Progress to Resolved returned HTTP 409 with no extra fields, then HTTP 200 after the fuller field set, and state read back 106. Resolved to Closed then read back 107 with no extra fields.

## Known Error publish

An active knowledge base titled Known Error exists. The problem user created a `kb_knowledge` article. `PATCH workflow_state=published` returned HTTP 200 and the body stayed `draft`. Decision for that Table API write: **approved-fallback**.

`publish_article` then returned HTTP 200 and the article read back `published`. The endpoint was removed before the phase ended.

## Links

`incident.u_caused_by` references `change_request` and is not read-only. `incident.problem_id` is absent. `incident.state` has no dictionary row on `incident`. `incident.incident_state` is an integer and is not read-only; the resolve that stuck wrote `state`, not `incident_state`. `incident.parent` read back as the problem. `problem.rfc` read back as the change. No custom field was created.

## Catalog text

`intake_request_from_catalog` copies `implementation_plan`, `backout_plan`, and `test_plan` byte for byte and does not prepend `Deployment method:`. `cm_agents` intake adds that line unless the text already starts with it. Catalog entries have to satisfy that themselves if a later phase compares the stored change field. ChangeManagementAgent is not edited for this.

## Approval

A non-admin probe user approved its own `sysapproval_approver` rows through the Table API. The normal change moved from Assess (`-4`) to Authorize (`-3`) to Scheduled (`-2`). The user had no direct role and `web_service_access_only=true`. Scripted approval is not a fallback.

## Detection grouping

End-to-end incidents leave `business_service` empty so detection groups by CI. The fork also groups by `business_service` when that field is non-empty. The change still takes its service from the existing CI row in the change fixtures.

## Fix plans

The fix catalog supplies every plan. The agents do not write a free-form implementation plan, backout plan, or test plan.

## Shared instance

The Personal Developer Instance was reclaimed on or before 2026-12-05. The replacement build is `glide-australia-02-11-2026__patch7w47-11-13-2026_11-18-2026_1917.zip`. `glide.buildname` and `glide.buildtag` are still absent. The other project's records and the residue from the previous instance are not on this instance. A 2026-12-06 read of the other project's markers was incidents 0, problems 0, changes 0, and articles 0.

The code still treats a second project's markers as not this build. Those markers are a correlation starting with `SYN-E2E-2026` and an article short description starting with `[SYN-E2E-20261120-0256-P01]`. The service-user names from that project are `syn.svc.e2e_incident`, `syn.svc.e2e_problem`, `syn.svc.e2e_change`, and `syn.svc.e2e_approver`. This build does not modify or delete rows that carry those markers.

`POST /api/sn_chg_rest/change/{sys_id}/ci` with body `{"cmdb_ci": "<ci sys_id>"}` returns HTTP 400 on this build. That probe body was not changed. The attach the affected-CI live test proved sends `cmdb_ci_sys_ids` and `association_type=affected`.

Decisions read the change seed (`SYN-CHG-`, `SYN-OPEN-`, `SYN-REL-`, `SYN-INC-`) and this build only (`E2E-INC-`, `E2E-PRB-`, and a change thread `SYN-E2E-E2E-` plus 8 hex digits plus `-CHG-` and an attempt). Signal (c) stays on the change-world generator, and that list is filtered the same way. An open priority 1 or 2 check in the change authority, the same check in go/no-go, and the cap and breaker ledger use that filter when they read ServiceNow. Those three are not built yet. The other project's rows are not inputs.

The authority approves only a change whose correlation is this build's thread id. A scenario that approves a change fails if any approval row on that change was approved or rejected by a user other than `syn.svc.change_authority`.

## Change-repository scenarios

Do not run `cm-agents scenario` on this PDI. Its clean-up deletes every `SYN-` change and incident that is not seed data. When a gate needs a change-repository scenario, run that repository's live test with pytest, then delete only that scenario's records by their exact thread id, using this build's `delete_owned`. Do not call the change repository's `_delete_one`. Do not edit the change repository. S01 is `tests/live/test_s01.py` in the change repository, followed by `tests/live/s01_gate.py` in this repository. The marker for that run is an exact `correlation_id` of `SYN-S01-` plus 8 hex digits. Each row is read back before it is deleted. Change tasks and conflicts are deleted as children of that change. `task_ci` is removed with the change, and a row that remains fails the cleanup. An incident with that correlation is deleted the same way.

A full `cm-agents` teardown and seed is part of the Phase 6 gate. It sweeps `correlation_idSTARTSWITHSYN-`. That sweep is not part of this phase. The other project's rows are already gone, and the command still deletes every `SYN-` row that the seed filter does not keep.

## Major incident stays open

Path 3 leaves the tier-1 P1 open. The case graph raises an emergency change from the catalog and links it to that incident. The authority holds the change `emergency_not_delegated`, and the approval rows stay requested. Service restoration depends on the held change. The incident agent does not apply a known-error workaround to a tier-1 P1 or P2, and the resolver simulator does not resolve it. The incident stays open until that change is no longer held.

## Failed rollback has no live run

A scenario request can set one `fail_at` pair, an environment and a step. The simulator fails a deployment step only when that step is one of `canary_10`, `canary_100`, `switch`, `batch_25`, `batch_50`, `batch_75`, `batch_100`, or `all`. `run_deployment` returns before `run_rollback` when the deploy outcome is `verified`. `run_rollback` fails only when that same step is `rollback` and the environment matches. One step cannot both fail the deploy and be `rollback`, so a scenario request cannot inject a failed rollback. The live attempt on 2026-12-03 closed successful and did not hold. `ChangeManagementAgent` was not edited. The hold code and the breaker are covered by `tests/unit/test_authority.py::test_a_failed_rollback_note_opens_the_breaker`: a `rollback_failed` note opens the breaker for a later change on that service, and the change that carries the note is excluded from its own breaker count. This path has no live run.

## Change-graph NameError

One E02 run failed inside the change graph with `NameError: name 'Any' is not defined`. That run was in a process that had already run other scenarios. The adapter printed the type and dropped the traceback. A later process ran E02 first, twice, and both runs entered the graph. Later `start_change` calls in that same process also entered the graph. The failure was not reproduced, so no frame names a line. A scan of `ChangeManagementAgent` found no runtime use of `Any` outside annotations, and every module that names `Any` imports it from `typing`. `failure_line` keeps the type, a short message, and the last eight frames, and the caller raises from the original exception. `ChangeManagementAgent` was not edited. If a later trace shows `get_type_hints` on `ChangeState`, the change in `cm_agents.graphs.state` is to keep `Any` in that module's globals at runtime, or to drop `from __future__ import annotations` on `ChangeState` so the annotation cannot lose the name.
