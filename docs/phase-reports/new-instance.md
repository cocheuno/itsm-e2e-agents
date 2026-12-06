# New instance

The Personal Developer Instance was reclaimed on or before 2026-12-05. This file records the recovery onto the replacement instance. The build is Australia patch 7, `glide-australia-02-11-2026__patch7w47-11-13-2026_11-18-2026_1917.zip`. `glide.buildname` and `glide.buildtag` are absent. The previous instance reported `glide-australia-02-11-2026__patch3-05-25-2026_06-12-2026_1106.zip`.

Phase 5 was not started. Nothing was pushed. The change-graph `NameError` is still open.

## KeyError `rows`

The first one-process run stopped in Phase 2. `GATE_EXIT=1`. Wall clock 164.5 seconds. The traceback is:

```
GATE START
PHASE2
dictionary tables=6573 columns=170244 source_tables=6573 source_columns=151306
tick triaged=0 known_error=0 restored=0 opened=0 advanced=0 outside incident updates=0
tick triaged=0 known_error=0 restored=0 opened=0 advanced=0 outside incident updates=0
Traceback (most recent call last):
  File "C:\Users\caronet\AppData\Local\Temp\e2e_reverify_gate.py", line 40, in <module>
    if run_phase2(settings) != 0:
  File "e2e/phase2.py", line 32, in run_phase2
    _prove_journal(admin, first, second)
  File "e2e/phase2.py", line 121, in _prove_journal
    for row in result["rows"]:
KeyError: 'rows'
WALL_CLOCK_SECONDS=164.5
GATE_EXIT=1
```

Those line numbers are the file before the fix. `_prove_journal` read `result["rows"]` on the dictionary returned by `run_tick`. That dictionary is `_triage_open()` merged with `on_tick()`. `_triage_open` has `created`, `triaged`, `matched`, `restored`, `skipped`, `outside`, and `harmful`. `on_tick` has `created`, `advanced`, `signature`, `changed`, and an empty `_result` when nothing advanced. The case `created` overwrites the handled `created`. The print label `known_error` is `matched`. The print label `opened` is the case `created`. Neither side puts `rows` on the dictionary. Both ticks printed `triaged=0 known_error=0 restored=0 opened=0 advanced=0` because the scenario tick does not insert the Phase 2 arrivals.

The old instance's Phase 2 gate passed because `run_tick` at `1df253f4ddde6bb7445949041d609be2f103b1cf` still did the arrival loop: `due_arrivals` at the pinned clock, each arrival handled as the incident user, and the return value included `"rows"`. `acc7f7f0dc41d00253008983719599bc6c57d573` rewrote `run_tick` to triage-open plus `on_tick` and dropped `rows`. Phase 5 changed `tick.py` and `case_graph.py` and did not put `rows` back. This is a code-path change. It is not a ServiceNow response shape, and it is not an archived local file.

The fix leaves the scenario tick as triage-open plus `on_tick`. `combine_tick` always attaches `rows`, including an empty list when the handler omits them. Phase 2 calls `run_arrival_tick`, which is the arrival loop: `due_arrivals` at `PHASE2_CLOCK` (`2026-10-24 16:00` UTC), each row handled as the incident user, `triage_index` for the CI class, service, and group, and known errors read with the incident client. `run_arrival_tick` returns `arrival_tick_result`, which keeps `rows`. `tick.py` does not use admin. Adding `rows: []` alone would only turn the `KeyError` into the assertion that Phase 2 did not handle one E01 arrival and five E02 arrivals. That assertion was not loosened, and the `KeyError` is not caught.

`tests/unit/test_phase2.py` reproduces it:

- `test_the_failed_gate_dictionary_has_no_rows_key` builds the idle scenario-tick dictionary, asserts `rows` is absent, and asserts `arrival_rows` raises `KeyError` with args `("rows",)`.
- `test_arrival_tick_result_keeps_the_rows_phase2_reads` locks the dictionary Phase 2 reads.
- `test_scenario_tick_merge_keeps_rows_when_the_handler_omits_them` locks `combine_tick`.

The next live Phase 2, after this fix and before the cleanup fix, passed and left six incidents. The first tick was `arrivals=6 created=6 triaged=6 known_error=1 restored=5 skipped=0`. The second tick was `arrivals=6 created=0 triaged=0 known_error=0 restored=0 skipped=12`. E01 `INC0010371` resolved, category `software`, priority 4. E02 `INC0010366` through `INC0010370` restored, category `software`, priority 4. Counts went from incidents 101 to 107. The following Phase 3 E02 then failed in `_require_seeded` before it wrote anything:

```
e2e.errors.WorldError: seeded state required before incidents=107 problems=1 articles=1 changes=0 endpoint_definitions=1 endpoint_operations=2
WALL_CLOCK_SECONDS=189.3
GATE_EXIT=1
```

`scenario_e02.py` was not edited. `SEEDED` stays incidents 101, problems 1, articles 1, changes 0.

That stop is a Phase 2 live-test defect. Phase 2 now uses `run_cleaned`. `finish_owned` requires the seeded counts before any write and stops there when leftovers are present, so a dirty start does not delete and does not run the ticks. After a snapshot exists, `_cleanup` runs on pass and on failure. `_cleanup` audits, then `delete_unkept`, which calls `delete_owned`. `require_seeded` runs again after the delete. If the work and the cleanup both fail, the work error propagates and the cleanup error is printed as `scenario cleanup failed`. Doctor runs only after `run_cleaned` returns. The growth check is unchanged: incidents after the ticks, minus incidents before, equals `first["created"]`.

The unit tests for that path are `test_owned_session_fails_fast_and_still_deletes_on_failure`, `test_phase2_uses_the_shared_cleanup_and_stops_when_the_seed_is_wrong`, and `test_phase2_cleanup_goes_through_the_guarded_delete`. Together with the KeyError tests, `tests/unit/test_phase2.py`, `tests/unit/test_cli.py`, `tests/unit/test_change_scenarios_audit.py`, and `tests/unit/test_no_admin_client.py` were 16 passed. Ruff was clean on `e2e/phase2.py`, `e2e/scenario_common.py`, and `tests/unit/test_phase2.py`.

The six leftover arrivals from the failed run were then removed with `delete_owned`, and only those six. The correlations were the five E02 arrivals and `E2E-INC-E01-ARR-001`, with no overlap against the seeded incidents. The recount was incidents 101, problems 1, articles 1, changes 0, endpoint definitions 1, endpoint operations 2. Doctor was ok. `change seed incidents: match=164 of 164 new=6`. The `new=6` figure is the six change-seed incidents whose fixture state is New. It is not these arrivals.

The other live tests in this repository are `tests/live/test_phase1.py`, `tests/live/test_phase2.py`, `tests/live/test_phase3.py`, and `tests/live/test_phase4.py`. Only Phase 2 left scenario records behind. Phase 3 runs E02 twice, and E02 deletes through `delete_owned` on pass and on failure. Phase 4 runs scenarios through `run_cleaned`. Its authority-read probe deletes created rows in a `finally`. `verify_categories` updates a knowledge category and does not insert incidents, problems, articles, or changes. `reject_other_plan` sweeps through `delete_owned`. `s01_gate` deletes the S01 thread through `delete_owned` and `delete_owned_change` after pytest, including when pytest returns non-zero. Phase 1 calls `run_gate`, whose own docstring says it leaves the world seeded. Its probes delete their own rows. That leftover seed is the gate's designed end state, not the arrival defect.

## Customer updates

The check is `e2e/update_xml.py` with `BUILD_SINCE` of `2026-10-20 00:00:00`. After the platform-name patterns were added, the recount was rows 353, hand-made 3, approved 2, endpoint 9, manifest 310, platform 29, orphan 0. `UPDATE_CHECK=ok`.

The 26 rows are the 2026-11-11 image burst. They are 26 of the 29 platform rows. The other three were already classified as platform before this pattern change, and they are not in the table: `taxonomy.category.new_content_job_last_run` (`99c91e200f201310a3483fd300d1b283`, scheduled taxonomy cursor), `glide.db.instant_alter.enabled` (`df2708cd0f24d310a3483fd300d1b2c4`, table create sets instant alter), and `Service-Desk Password Reset for Local ServiceNow` (`e4d916600f201310a3483fd300d1b2ed`, scheduled password-reset process).

Every row in the table has `sys_created_by=admin` on the customer update, markers none, and a classification that is the `_PLATFORM` substring of the target or the record name. The evidence is the inner record. No job in either repository is named as the writer. These rows were not deleted.

The change-repository classifier has no platform bucket. Its read-only recount of the same customer updates was hand-made 3, approved 2, manifest 120, orphan 228. The three hand-made rows are the `incident.u_caused_by` rows below. The 26 platform rows sit inside the 228 orphans.

| Type | Target | Action | sys_created_by | sys_created_on | Classification | Evidence |
|---|---|---|---|---|---|---|
| Business Rule | Real time conversion for indicators | INSERT_OR_UPDATE | admin | 2026-11-11 06:19:52 | platform performance analytics conversion rule | `02e85a240f201310a3483fd300d1b269`, name `sys_script_b9452ebcffa42210583fffffffffff7f`, collection `sys_report_source`, active false, script 160, inner admin 2025-03-25 13:22:18 |
| Business Rule | Real time conversion for indicators | INSERT_OR_UPDATE | admin | 2026-11-11 06:19:52 | platform performance analytics conversion rule | `0ae85a240f201310a3483fd300d1b256`, name `sys_script_8df67f1cff002210583fffffffffffb0`, collection `pa_cubes`, active false, script 163, inner admin 2025-02-27 09:40:26 |
| Business Rule | Real time conversion for indicators | INSERT_OR_UPDATE | admin | 2026-11-11 06:19:51 | platform performance analytics conversion rule | `42e85a240f201310a3483fd300d1b231`, name `sys_script_2cf9f8d9ffa02210583fffffffffffcf`, collection `pa_breakdown_mappings`, active false, script 172, inner admin 2025-03-26 18:49:35 |
| Business Rule | Real time conversion for indicators | INSERT_OR_UPDATE | admin | 2026-11-11 06:19:52 | platform performance analytics conversion rule | `46e85a240f201310a3483fd300d1b24d`, name `sys_script_64ab3ec1ff202210583fffffffffffb3`, collection `pa_job_indicators`, active false, script 172, inner admin 2025-03-26 09:40:36 |
| Business Rule | Real time conversion for indicators | INSERT_OR_UPDATE | admin | 2026-11-11 06:19:52 | platform performance analytics conversion rule | `4ee85a240f201310a3483fd300d1b25f`, name `sys_script_8f771805ff102210583fffffffffffba`, collection `pa_indicators`, active false, script 157, inner admin 2025-03-13 11:22:13 |
| Business Rule | Real time conversion for indicators | INSERT_OR_UPDATE | admin | 2026-11-11 06:19:52 | platform performance analytics conversion rule | `82e85a240f201310a3483fd300d1b244`, name `sys_script_615c4a0d37a02210583f5a9be2924bca`, collection `sysauto_pa`, active false, script 151, inner admin 2025-03-26 06:28:05 |
| Business Rule | Real time for breakdowns and jobs | INSERT_OR_UPDATE | admin | 2026-11-11 06:19:52 | platform performance analytics conversion rule | `4ee85a240f201310a3483fd300d1b23a`, name `sys_script_4b7528ed37202210583f5a9be2924bb0`, collection `pa_indicators`, active false, script 157, inner admin 2025-03-27 11:58:05 |
| Business Rule | PA ULB Conversion on Enable | INSERT_OR_UPDATE | admin | 2026-11-11 06:19:52 | platform performance analytics conversion rule | `c2e85a240f201310a3483fd300d1b272`, name `sys_script_f6f3e79293110210ff43ac29848918e4`, collection `pa_indicators`, active false, script 635, inner admin 2024-04-04 00:11:26 |
| Business Rule | Disable sys_hub_flow inactive clicks | DELETE | admin | 2026-11-11 06:18:48 | platform removed inactive-click rule | `26a85e200f201310a3483fd300d1b2d6`, name `sys_script_2fe059e37f3702101ea008a6cc866516`, collection `sys_hub_flow`, active true, script 398, inner admin 2024-08-09 17:15:27, inner updated 2025-10-03 15:19:35 |
| Business Rule | Disable par_visualization_configuration | DELETE | admin | 2026-11-11 06:18:49 | platform removed inactive-click rule | `36a89e200f201310a3483fd300d1b267`, name `sys_script_b981c7bfffb32210ff00ffffffffffb7`, collection `par_visualization_configuration`, active true, script 153, inner system 2026-06-12 22:01:49 |
| Business Rule | Disable sys_hub_action_type_definition i | DELETE | admin | 2026-11-11 06:18:48 | platform removed inactive-click rule | `66a85e200f201310a3483fd300d1b26f`, name `sys_script_0e36956b7f3702101ea008a6cc866589`, collection `sys_hub_action_type_definition`, active true, script 416, inner admin 2024-08-09 17:38:34, inner updated 2025-10-03 15:19:22 |
| Business Rule | Disable sys_pd_activity_definition inact | DELETE | admin | 2026-11-11 06:18:49 | platform removed inactive-click rule | `f2a89e200f201310a3483fd300d1b23d`, name `sys_script_80d5eea043a8121020e9145f15b8f269`, collection `sys_pd_activity_definition`, active true, script 405, inner admin 2024-09-06 22:31:39, inner updated 2025-10-03 15:20:23 |
| Auto Flush | pa_dm_delta_changes | INSERT_OR_UPDATE | admin | 2026-11-11 06:19:52 | platform performance analytics auto flush | `1ee85a240f201310a3483fd300d1b28a`, name `sys_auto_flush_47ed1cf453313010b41dddeeff7b12ad`, active false, inner admin 2021-08-03 09:29:23 |
| Auto Flush | pa_dm_delta_task_state | INSERT_OR_UPDATE | admin | 2026-11-11 06:19:52 | platform performance analytics auto flush | `5ae85a240f201310a3483fd300d1b28f`, name `sys_auto_flush_6210c824ff202210583fffffffffff45`, active false, inner admin 2025-03-24 06:40:09 |
| Auto Flush | pa_cdc_transfer_changes_performance | INSERT_OR_UPDATE | admin | 2026-11-11 06:19:52 | platform performance analytics auto flush | `5ee85a240f201310a3483fd300d1b285`, name `sys_auto_flush_11aa4b019f411210866a62198a0a1cb4`, active false, inner admin 2024-10-03 11:01:33 |
| Scheduled Data Collection | Incremental all changes snapshot | INSERT_OR_UPDATE | admin | 2026-11-11 06:19:38 | platform performance analytics data collection | `32d816240f201310a3483fd300d1b2ec`, name `sysauto_dm_cdc_collector_1d996a38ff322210a3bbffffffffffe7`, active false, inner admin 2025-07-15 09:59:01 |
| Scheduled Data Collection | First snapshot | INSERT_OR_UPDATE | admin | 2026-11-11 06:19:38 | platform performance analytics data collection | `3ed856240f201310a3483fd300d1b20b`, name `sysauto_dm_cdc_collector_3b35e9054300121091d000a09fb8f261`, active false, inner admin 2024-08-14 10:36:27 |
| Scheduled Data Collection | Incremental daily snapshot | INSERT_OR_UPDATE | admin | 2026-11-11 06:19:38 | platform performance analytics data collection | `bed816240f201310a3483fd300d1b2e4`, name `sysauto_dm_cdc_collector_079dbd16770230101b512608c8106195`, active false, inner admin 2021-08-20 18:33:16 |
| Password Reset Process | Demo Self-Service Process 1 | INSERT_OR_UPDATE | admin | 2026-11-11 06:23:51 | platform password-reset process | `20d956600f201310a3483fd300d1b253`, name `pwd_process_528ccd35eb32010045e1a5115206fe74`, active false, inner admin 2013-07-26 17:42:38 |
| Password Reset Process | Default Self Service | INSERT_OR_UPDATE | admin | 2026-11-11 06:23:52 | platform password-reset process | `24d956600f201310a3483fd300d1b2f4`, name `pwd_process_c6b0c20667100200a5a0f3b457415ad5`, active true, inner cheng.liu 2015-05-29 18:17:29, inner updated by admin in this burst |
| Password Reset Process | Employee Self-Service Process for Local ServiceNow | INSERT_OR_UPDATE | admin | 2026-11-11 06:23:52 | platform password-reset process | `2cd956600f201310a3483fd300d1b2b5`, name `pwd_process_6993473fbf020100710071a7bf073926`, active false, inner admin 2013-06-26 00:42:36 |
| Password Reset Process | Demo Self-Service Process 2 | INSERT_OR_UPDATE | admin | 2026-11-11 06:23:52 | platform password-reset process | `6cd996600f201310a3483fd300d1b218`, name `pwd_process_f35d0175eb32010045e1a5115206fe36`, active false, inner admin 2013-07-26 17:45:12 |
| System Property | taxonomy.category.new_feature_alert | INSERT_OR_UPDATE | admin | 2026-11-11 06:23:39 | platform taxonomy feature alert | `29c91e200f201310a3483fd300d1b2d7`, name `sys_properties_a0a13a03779a1110cd1b756f1b5a9958`, type boolean, value length 5, inner admin 2022-10-07 08:53:57 |
| System Property | com.snc.pa.dm.enable.mlb | INSERT_OR_UPDATE | admin | 2026-11-11 06:19:51 | platform performance analytics property | `4ae85a240f201310a3483fd300d1b217`, name `sys_properties_e65af6f78cd903100a22deb6dd2b4e3e`, type boolean, value length 5, inner system 2026-06-12 21:42:10, inner updated admin 2026-11-11 06:19:45 |
| System Property | com.snc.pa.replication.status | INSERT_OR_UPDATE | admin | 2026-11-11 06:19:45 | platform performance analytics property | `e8e856240f201310a3483fd300d1b2b6`, name `sys_properties_f2d856240f201310a3483fd300d1b20d`, type string, value length 4, inner admin 2026-11-11 06:19:38 |
| Crypto Module Key Policy | (empty target) | INSERT_OR_UPDATE | admin | 2026-11-11 06:23:57 | platform crypto module key policy | `39d912a00f201310a3483fd300d1b27b`, name `sys_kmf_module_key_policy_31d912a00f201310a3483fd300d1b277`. Payload is table `sys_kmf_module_key_policy`, action INSERT_OR_UPDATE, inner by admin, inner on 2026-11-11 06:23:57, scope global, no name and no collection, markers none |

The two approved rows are not in the 26: `change.conflict.ci_maint_sched` (`48816c680fc1db10a3483fd300d1b23a`) and Global Infrastructure (`c0816c680fc1db10a3483fd300d1b274`). The nine endpoint rows are the `[E2E] Problem State` definition and its move and `publish_article` operations. The live seed count is one definition and two operations.

### Where `incident.u_caused_by` is

The column is on `incident`. Element `u_caused_by`, label `Caused by Change`, type reference, reference `change_request`, active true, dictionary sys_id `c5b17cac0f45db10a3483fd300d1b2c9`. Teardown does not delete it. Its three customer updates are the hand-made count, all INSERT_OR_UPDATE by admin on 2026-12-05, and they are not among the 26:

| Type | Target | Name | sys_id | sys_created_on |
|---|---|---|---|---|
| Form Layout | Incident | `sys_ui_section_bf1d96e3c0a801640190725e63f8ac80` | `ac52fcec0f45db10a3483fd300d1b24e` | 2026-12-05 19:23:03 |
| Dictionary | Incident.Caused by Change | `sys_dictionary_incident_u_caused_by` | `b852fcec0f45db10a3483fd300d1b290` | 2026-12-05 19:23:04 |
| Field Label | Incident.Caused by Change | `sys_documentation_incident_u_caused_by_en` | `f852fcec0f45db10a3483fd300d1b293` | 2026-12-05 19:23:04 |

The first change seed, before these three rows, failed with `SeedError` on a `u_caused_by` mismatch for `SYN-INC-0085`. The partial load was torn down (`TEARDOWN_EXIT=0`, wall clock 799.7 seconds) and the column remained. The successful seed then loaded the field: fixture 74, loaded 74, PDI 74, `parent_used` 0. `SYN-INC-0085` is `INC0010182`, state 6, close code `Workaround provided`, `u_caused_by` `d197f0280f09db10a3483fd300d1b214`.

### Where the first failed change seed appears

Name-marker customer updates, regardless of classification: 201. Of those, 18 names contain a current change-manifest id and 183 do not. Hours: 2026-12-05 17 has 1, hour 18 has 28, hour 19 has 128, hour 20 has 44.

Hour 17 is one Blackout Schedule DELETE, target `SYN-PROBE service scope`, at 2026-12-05 17:30:21, name `cmn_schedule_blackout_65889ce40f81db10a3483fd300d1b2d5`. That is a deleted probe. It is not the failed seed and not one of the 26.

Hour 18 is the failed seed, 18:08:48 through 18:11:41, before the successful seed and before the 19:23 field updates. All 28 have `current_id=no`:

| Type | Action | Count |
|---|---|---|
| Standard Change Template | INSERT_OR_UPDATE | 6 |
| Standard Change Template Value | INSERT_OR_UPDATE | 6 |
| Catalog Item Category | INSERT_OR_UPDATE | 6 |
| Catalog Items Catalog | INSERT_OR_UPDATE | 6 |
| Table | DELETE | 2 |
| Table Transform Map | DELETE | 2 |

The six templates are SYN Standard rotate TLS certificate, OS patch on a non-PROD server, restart application service, update DNS CNAME, scale out web tier node, and toggle a configuration flag. The two table DELETEs are SYN Change Import (`sys_db_object_41e1e4e80fc1db10a3483fd300d1b23a`, 18:11:18) and SYN Incident Import (`sys_db_object_c1f1e02c0fc1db10a3483fd300d1b286`, 18:11:33). The two transform-map DELETEs are SYN Change Import (`sys_transform_map_5cf1602c0fc1db10a3483fd300d1b269`, 18:11:29) and SYN Incident Import (`sys_transform_map_07f1e42c0fc1db10a3483fd300d1b20f`, 18:11:41). Teardown's customer-update query matches the import-table names. It does not sweep the SYN Standard template and catalog names, so those INSERT rows remain.

Field Map rows are separate because the marker is in the payload. There are 108. Hour 18 is 43 DELETE, the torn-down first seed. Hour 19 is 45 INSERT_OR_UPDATE, the successful seed. Hour 20 is 20 INSERT_OR_UPDATE, the e2e seed. The 43 deletes are change-repository orphans and, in the e2e check, manifest detail `change seed`. They are not in the 26.

Hour 19 is the successful seed: Catalog Item Category 6, Catalog Items Catalog 6, Dictionary 48, Field Label 48, Standard Change Template 6, Standard Change Template Value 6, Table 4, Table Transform Map 4. Hour 20 is the e2e seed: Dictionary 21, Field Label 21, Table 1, Table Transform Map 1.

## Discover comparison

`e2e discover` on this instance exited 0. Wall clock 131.5 seconds. Residue was 0 on change_request, change_task, incident, problem, kb_knowledge, task_ci, sysapproval_approver, sysapproval_group, sys_user, sys_user_grmember, sys_user_has_role, the three probe-marker counts, sys_ws_definition, and sys_ws_operation. The render was compared with the committed `docs/DISCOVERY.md` and was not left in its place, because the renderer stops at Section 8 and would drop the later sections. The committed file stayed. The notes added in this recovery sit on top of that file.

`incident.problem_id` is absent in both files. The probe that writes `problem.primary_known_error_article` was not run.

A section marked same matched the committed behavior. A new sys_id or a new change number is recorded in the evidence and is not a behavior difference. This is a new instance, so those identifiers differ.

| Probe | Mark | Evidence |
|---|---|---|
| Email gate | same | Identical. `glide.email.smtp.active` is false and no active email account exists. |
| Dictionary | same | Identical, including `incident.problem_id` `[]` and `incident.u_caused_by` reference to `change_request`, active true. |
| Choice values | same | Identical, including close code `Known error`. |
| approval | same | Decision verified. `direct_role_count=0`, `roles` `[]`, `final_state` `-2`, `final_approval` `approved`, `web_service_access_only` true, change reached Scheduled. Membership set is Conditional Script Writer, Change Management, and CAB Approval. The new render lists that set as Change Management, CAB Approval, Conditional Script Writer. The new change number is `CHG0033103`. The committed file has `CHG0047172`. The new decision sentence does not repeat the `change_manager` / `sn_change_write` sentence. That sentence remains in the Phase 4 section, which this discover did not rewrite. |
| parent | same | Decision verified. `incident.parent` read back as the problem. The parent sys_id differs (`80fe3ce00f89db10a3483fd300d1b230` against `1356ef16c3a8d390aef2be1d0501310d`). |
| rfc | same | Decision verified. `problem.rfc` read back as the probe change. `stuck` false. The returned sys_id differs. |
| states | same | Identical, including the partial decision. The Table API walk is not the approved fallback. |
| knowledge | same | Decision `approved-fallback`. Table API publish stayed draft. The created article sys_id differs. |
| problem_state | same | Identical. Decision failed. Writes of `problem_state` did not move `state` through every state to Closed. One HTTP 409 inside the endpoint path, then the record was already at the target. |
| endpoint | same | Decision verified. Operations `move` and `publish_article` were installed and removed. One operation sys_id differs. |
| incident_writes | same | Decision verified. Category, priority, assignment, work notes, parent, and comment read back with `stuck` false. Resolve returned 200 with close code `Solution provided`. `Known error` returned HTTP 403 from business rule `Check if Known error article required`. The rule sys_id on this instance is `f30fb8240f89db10a3483fd300d1b2d5`. The committed file has `cb76e716c3a8d390aef2be1d050131da`. Admin also received 403. The parent sys_id in the write sample differs. |
| problem_writes | different | The committed probe also writes `primary_known_error_article`. This run did not. The question and the step list in the new render omit that field. The steps that did run, `known_error`, `parent`, and `work_notes`, returned HTTP 200 with `stuck` false. Roles stayed `problem_coordinator`. `knowledge_roles` was empty. Decision verified for those steps. |
| roles | same | Identical. Decision verified. `admin` was not granted. |
| Residue | same | Every count is 0 in both files. The new render labels the three probe-marker rows `E2E-PROBE`. The committed file labels them `SYN-E2E-PROBE`. The current `PROBE_TAG` is `E2E-PROBE`. |
| Section 8 | same | The thirteen verdicts match, including `incident.problem_id` absent and `incident.u_caused_by` verified. The new render ends at this section. |

The committed file then has thirty sections this discover does not emit: Resolved and Closed parent, Password policy, Known error close code, Known-error work note after publish, Known-error blast, Other problem writes, Known-error link without the article field, Repair proposal, Closed parent on the seeded history, Category by CI class, Repair, Phase 2 known-error close, Incident read of the known-error article, Phase 3, Shared PDI, Phase 4 authority access, Phase 4 effective roles, Phase 4 approval groups, Phase 4 negative writes, Other project's users, Phase 4 change read, Phase 4 change work notes, Phase 4 approval negatives by effect, Phase 4 problem role set, Phase 4 incident and change practice, Other project's users set inactive, Phase 4 approval side effects, Phase 4 private knowledge base, Phase 4 probe knowledge base residue, and Phase 4 decision evidence. Those were not marked same from this discover.

Separate read-only checks against the sections that do exist:

| Check | Mark | Evidence |
|---|---|---|
| Simulated `opened_at` | same | The incident user submitted `2020-01-15 08:00:00` and the platform stored `2026-12-05 20:22:54` on `INC0010262`. `incident_user_sticks` false. Admin stored `2020-01-15 08:00:00`. `admin_sticks` true. The write ACL is `task.opened_at`, operation write, active, `admin_overrides` true, roles `admin`. There is no `incident.opened_at` write ACL. This matches the committed Simulated `opened_at` section. |
| Resolved and Closed parent | same | A probe problem user set `parent` on a Resolved incident. The read-back equalled the write and state stayed 6. Clearing it left `parent` empty and state 6. On a Closed incident the set returned HTTP 200, `parent` empty, state 7. The clear also left `parent` empty. The committed section's `stuck=true` means the Resolved parent persisted. Discover's `stuck=false` on the rfc probe means a different write did not stick. |
| Role contains | same | Expected against actual, missing none, extra none. Counts: `sn_incident_write` 26, `problem_task_analyst` 7, `problem_coordinator` 45, `sn_change_write` 22, `audit_viewer` 0, `sn_change_read` 16, `sn_incident_read` 19, `sn_problem_read` 9. The change user's direct roles are `audit_viewer`, `sn_change_write`, and `sn_incident_write`. The only group is Conditional Script Writer. Inherited count 29. `DIFFERENT=False`. |
| Auto-close configuration | same | `glide.ui.autoclose.time=7`. `com.snc.incident.autoclose.basedon.resolved_at=true`. One business rule, active, when after, not on insert, update, delete, or query. `defines_autoCloseIncidents` true. Script length 1541. `sysauto_script` search returned 0. One `sys_trigger`, name `Autoclose Incidents`, state 0, trigger type 10, repeat `1970-01-01 01:00:00`. This matches the committed configuration. This read did not observe the job closing the seeded incidents. |
| Direct roles | same | Incident: `problem_task_analyst`, `sn_incident_write`. Problem: `problem_coordinator`, `sn_change_read`. Change: `audit_viewer`, `sn_change_write`, `sn_incident_write`. Authority: `audit_viewer`, `sn_change_read`, `sn_incident_read`, `sn_problem_read`. The 2026-12-01 bullet in Phase 4 effective roles lists the authority direct roles as the three read roles and omits `audit_viewer`. The later sentence in Phase 4 change work notes, and `e2e/accounts.py`, record the direct `audit_viewer` grant. The read matches that later sentence. |

The first discover on this instance left three probe users because cleanup refused the delete. Those three were removed by a direct admin Table API DELETE. The successful discover above removed its own probe users through the guarded cleanup. Those two removals are separate.

## Change seed and the three live tests

The first seed failed as described above and was torn down. The second seed, `cm-agents seed --seed 42 --anchor 2026-10-27`, exited 0. Wall clock 952.4 seconds. Load 921.3 seconds. Created 5095. Fixture hash `9131ae609660986728b97188837af2b09efd165cd5a9952f5885cf4e9042007d`. Anchor `2026-10-27 00:00:00`.

| Check | Fixture | PDI | Target | Within |
|---|---:|---:|---:|---|
| change_request historical | 1500 | 1500 | 1500 | yes |
| change_request open | 25 | 25 | 25 | yes |
| change_request release | 20 | 20 | 20 | yes |
| incident | 164 | 164 | 150 | yes |
| incident p1 | 10 | 10 | 10 | yes |
| cmdb_ci | 300 | 300 | 300 | yes |
| cmdb_rel_ci | 557 | 557 | 600 | yes |
| sys_user_group | 6 | 6 | 6 | yes |
| sys_user | 40 | 40 | 40 | yes |
| cmn_schedule | 2 | 2 | 2 | yes |
| task_ci | 2400 | 2400 | 2400 | yes |
| std_change_record_producer | 6 | 6 | 6 | yes |
| std_change_proposal | 6 | 6 | 6 | yes |
| std_change_producer_version | 6 | 6 | 6 | yes |
| std_change_template | 6 | 6 | 6 | yes |
| cmn_schedule_blackout | 0 | 0 | 2 | exception, policy code |

`incident u_caused_by` fixture 74, loaded 74, PDI 74, `parent_used` 0. Resolved or closed 158, `resolved_at` empty 0, resolved before opened 0. Number-empty changes 0, incidents 0. Field check changes 1545, incidents 164, ok. Environment Production 184, Test 42, empty 74. Frequency matched the ground truth: SYN HR Portal 7.8, SYN Online Store 7.9, SYN Order Fulfillment 3.1, SYN Payments 8.7.

Doctor after that seed exited 0. Later doctor lines print `change seed: SYN-CHG-=1500 SYN-INC-=164 syn-ci=296` and `change seed incidents: match=164 of 164 new=6`, with `doctor: ok`. The seed check above counted `cmdb_ci` 300 of 300. The doctor `syn-ci=296` line was not treated as a new failure because `doctor.ok` stayed true. `new=6` is the fixture New count.

The three change-repository live tests, each followed by this repository's guarded delete:

| Test | Result | Record | Cleanup |
|---|---|---|---|
| `tests/live/test_affected_ci.py` | 1 passed in 6.32 seconds | affected CI count 1, state `-5`, `CHG0033098` | The test's own follow-up left 0. That delete is the test helper, not `delete_owned`. |
| `tests/live/test_s01.py` | 1 passed in 47.29 seconds | thread `SYN-S01-a4ef2809`, `CHG0033099`, standard, state 3, close code successful, start `2026-11-08 03:00:00` | Guarded delete: changes 1, incidents 0, audited 1, forbidden none, removed changes 1, removed incidents 0, left changes 0, left incidents 0 |
| `tests/live/test_s02.py` | 1 passed in 103.55 seconds | thread `SYN-S02-b00b0c89`, `CHG0033100`. Paused at risk 4, impact 3, state `-4`. Resumed at state `-2` | Guarded delete of the resumed change: changes 1, incidents 0, audited 1, forbidden none, removed 1, left 0 |

The CI-attach probe body was not edited. `POST /api/sn_chg_rest/change/{sys_id}/ci` with `{"cmdb_ci": "<ci sys_id>"}` returns HTTP 400 on this instance. The attach the live test proved sends `cmdb_ci_sys_ids` and `association_type=affected`.

The e2e seed then exited 0. Wall clock 312.7 seconds. Counts: incidents 101, problems 1, articles 1, changes 0, endpoint definitions 1, endpoint operations 2. The post-seed doctor was ok.

## One-process gate

One process ran Phase 2, then Phase 3 (E02 twice, then the pmsynth read), then the Phase 4 subset: E02, E04, E06, E08, E09, and E11 once each, then the S01 replacement. No scenario was rerun by hand. `WALL_CLOCK_SECONDS=1120.4`. `GATE_EXIT=0`.

Before each scenario, doctor printed pins match, the patch 7 `glide.war`, email off, `SYN-CHG-=1500`, `SYN-INC-=164`, `syn-ci=296`, change-seed incidents 164 of 164 with `new=6`, `shared instance: no writes by the other project in the last 60 minutes`, and `doctor: ok`.

| Step | Before | After |
|---|---|---|
| Phase 2 | incidents 101, problems 1, articles 1, changes 0, endpoint definitions 1, endpoint operations 2 | same, after the guarded delete. During the ticks the count was incidents 107. Created: `INC0010372` through `INC0010376` restored, `INC0010377` resolved, all category `software`, priority 4. First tick arrivals 6, created 6, triaged 6, known error 1, restored 5. Second tick created 0. Audit changes 0, forbidden none. `phase 2: pass` |
| Phase 3 E02, first | incidents 101, problems 1, articles 1, changes 0, endpoints 1 and 2. Fifth checkout problems 0, problems 1 | incidents 101, problems 1, articles 1, changes 0. During the run, fifth checkout problems 1 and problems 2. Outcome approve. Problem `PRB0040019` state 107, known error true, article `KB0010006`. Guard 0. Audit changes 1, forbidden none |
| Phase 3 E02, second | incidents 101, problems 1, articles 1, changes 0, endpoints 1 and 2. Fifth checkout problems 0, problems 1 | incidents 101, problems 1, articles 1, changes 0. During the run, fifth checkout problems 1 and problems 2. Outcome approve. Problem `PRB0040020`, article `KB0010007`. Guard 0. Audit changes 1, forbidden none |
| Phase 3 pmsynth | the read follows the second E02, which had already restored the seeded counts | `pmsynth incidents=0`. Phase 3 done |
| Phase 4 E02 | incidents 101, problems 1, articles 1, changes 0, endpoints 1 and 2 | same. Outcome approve. Audit changes 1, forbidden none |
| Phase 4 E04 | incidents 101, problems 1, articles 1, changes 0, endpoints 1 and 2 | same. Template `SYN Standard restart application service`, approvals 0, type standard, state 3, close successful, created by the change user. Problem `PRB0040022` state 107, known error true. Guard 0 |
| Phase 4 E06 | incidents 101, problems 1, articles 1, changes 0, endpoints 1 and 2 | same. Burst opened nothing. Decoy hold `rca_unconfirmed`, problem `PRB0040023` state 101. Cache problem `PRB0040024` state 103, known error true, article `KB0010010`, change none. Guard 0 |
| Phase 4 E08 | incidents 101, problems 1, articles 1, changes 0, endpoints 1 and 2 | same. Negative change HTTP 403, negative incident HTTP 404, negative problem HTTP 200, and the approval row stayed `requested`. Forbidden fields none. Type normal, state 3, close successful. Outcome approve. Guard 0. Problem `PRB0040025` |
| Phase 4 E09 | incidents 101, problems 1, articles 1, changes 0, endpoints 1 and 2 | same. Hold `criterion_unreadable`. Type normal, state `-4`, close empty. Approval rows stayed `requested`, including the authority user. Guard 0. Problem `PRB0040026` state 103, known error true |
| Phase 4 E11 | incidents 101, problems 1, articles 1, changes 0, endpoints 1 and 2 | same. Hold `rca_unconfirmed`. Approvals 0. Guard 0. Audit changes 0, forbidden none. Problem `PRB0040027` state 101, known error false |
| S01 replacement | incidents 101, problems 1, articles 1, changes 0, endpoints 1 and 2. Other project incidents 0, problems 0, changes 0, articles 0 | same counts. Other project still 0. Thread `SYN-S01-ad12b83a`, `CHG0033111`, standard, state 3, close code successful, start `2026-11-08 03:00:00`. Pytest 1 passed in 30.03 seconds. Delete requested 1, audit changes 1, forbidden none, deleted threads 1 |

This S01 thread is the gate's replacement run. It is not the earlier `SYN-S01-a4ef2809` / `CHG0033099` live test.
