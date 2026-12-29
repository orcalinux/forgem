# M3.6 Phase 03 final acceptance

14 December 2026 (UTC). This maps every VS-01 criterion (AC1–AC14), every QEMU criterion
(QAC1–QAC9) and the REN-01 additions (R1–R7) to evidence that already exists in this
repository. All criteria are proposed, owner-approved and derived from `PRODUCT_VISION.md`
(the original directive is unavailable). Every result below comes from test-authored,
deterministic firmware and evidence.

## Verification classes

| Class | What was verified | Where |
|---|---|---|
| Portable software | Unit, filesystem and widget tests on Ubuntu, macOS and Windows, Python 3.10 and 3.12 | Hosted runs listed below |
| Simulator (hosted) | Renode 1.17.1, xPack QEMU 9.2.4-1, Arm GNU Toolchain 14.2.Rel1 and its GDB, pinned by SHA-256, on Ubuntu | "Ubuntu real engines (pinned)" job |
| Simulator (local) | The same pinned engines on Debian Linux | `../m3-1/` to `../m3-5/` |
| Native platform engines | **Not verified** on Windows or macOS | — |
| Physical hardware | **Not verified.** No probe or board was used. | — |

## Hosted runs

| Milestone | Commit | Run | Result |
|---|---|---|---|
| M3.1 portable gate | `ce34941` lineage | `49175412566`, QEMU ceiling in `49214437288` on `526cbe3` | passed |
| M3.2 | `4bfd6dc` | `49182398308` | 7/7 passed |
| M3.3a | `0aafbc2` | `49195959181` | 8/8 passed |
| M3.3b | `cdbce23` | `49206151076` (after failed `49198134722` and `49204251224`, kept) | 8/8 passed |
| M3.3c | `03fbf82` | `49220944541` | 8/8 passed |
| M3.4 | `91617c9` | `49235000396` (after failed `49228423132` on `d204a15`, kept) | 8/8 passed |
| M3.5 | `d20f260` | `49243788588` | 8/8 passed |
| M3.6 provenance assertions | `7a81332` | `49247372562` | 8/8 passed |
| M3.6 CLI Q2 test and final acceptance run | `e193931` | `49251023736` | 8/8 passed |
| M3.6 final-acceptance record (evidence only) | `40b213a` | `49254674570`: attempt 1 failed (macOS Python 3.10 cancelled, no hosted runner acquired, no step ran); attempt 2 re-ran that job. Record in `../ci-49254674570/` | 8/8 passed on attempt 2 |

## VS-01

| ID | Evidence | Result |
|---|---|---|
| AC1 | `test_real_golden.py` builds with the pinned Arm GCC and asserts that the manifest's `build.elf_sha256` equals the built ELF (Renode and QEMU). Project creation: `test_real_golden.py`, `test_real_records.py`. | Met (Linux) |
| AC2 | Renode runs to its limit (`ran-to-limit`) in the golden tests; `test_the_monitor_protocol_has_one_handler`; clean shutdown in `test_gui_debug_session_restarts_and_stops_cleanly[renode]` and `test_a_recorded_run_leaves_no_engine_work_folder`. | Met (Linux) |
| AC3 | `.repl`/`.resc` generation: `test_simulator.py` and every real Renode run; provenance without values: `test_renode_capture.py` (SHA-256 of the exact bytes, sensitive keys excluded, prelaunch notice). | Met (Linux) |
| AC4 | `test_renode_record_keeps_every_uart_byte`, `test_every_byte_value_and_invalid_utf8_are_kept`, `test_many_tiny_chunks_keep_a_contiguous_index_within_the_cap`, `test_output_beyond_the_cap_is_truncated_and_counted`; index clock `host-monotonic`. | Met (Linux engine; index tests portable on POSIX) |
| AC5 | `test_gui_debug_session_restarts_and_stops_cleanly[renode]` (breakpoints, variable reads, restart); GDB privacy: `test_without_the_gdb_values_grant_no_value_is_kept`, `test_project_request_alone_does_not_grant_the_native_outputs`. | Met (Linux) |
| AC6 | `test_raw_trace_and_named_peripheral_log_keep_their_clocks` (read with the release's test-only reader), `test_native_trace_that_hits_the_staging_ceiling_is_incomplete`, `test_a_crash_finalizes_without_claiming_a_complete_trace`. | Met (Linux) |
| AC7 | `test_assertions.py` (truncation matrix, lower-bound counts, missing evidence gives `skip`); golden Renode pass and fault runs reproduce offline through `forgem records check`. | Met |
| AC8 | `test_a_finalized_record_round_trips_and_validates`, `test_complete_means_finalized_not_passed`, `test_records_are_listed_and_reopened_with_an_offline_verdict` (GUI), `test_records_commands_and_their_exit_codes` (CLI), `test_a_changed_artifact_fails_the_integrity_check`. | Met (POSIX) |
| AC9 | `test_default_caps_and_staging_ceiling`, `test_concurrent_processes_share_one_budget`, `test_retention_deletes_the_oldest_unpinned_finalized_records`, `test_pinned_records_are_never_deleted`, `test_pinned_records_over_the_budget_refuse_and_are_kept`, `test_a_refused_recording_offers_run_without_recording` (GUI Q2), `test_pinned_records_over_the_budget_make_record_exit_2_and_no_record_runs` (CLI Q2: exit 2 with `--record`, no new record with `--no-record`; hosted in `49251023736`). | Met (POSIX) |
| AC10 | `test_a_killed_recorder_leaves_an_interrupted_record_that_recovery_closes`, `test_an_interrupted_record_is_finalized_only_after_confirmation`, `test_a_renode_killed_while_running_leaves_a_finalized_crash_record`. | Met (POSIX; Linux engine) |
| AC11 | M3.2: measured event-loop gaps 20.2 ms (workspace restore), 12.0 ms (SVD) and 14.4 ms (New Project catalog) under slowed loaders, bound 250 ms (`../m3-2/README.md`); M3.5: `test_a_slow_review_never_stalls_the_window_and_stale_answers_are_dropped`. | Met (Linux measurement; portable tests on all three OSes) |
| AC12 | The pinned Ubuntu engine job ran `test_real_golden.py` in `49243788588` and `49247372562` (95 passed each; the latter also asserts the recorded ELF SHA-256 and the launch allowlist). Hardware is not claimed. | Met |
| AC13 | `test_no_permissions_means_recording_is_off`, `test_saved_permissions_are_bound_to_this_folder`, `test_another_user_id_does_not_match`, `test_the_shared_request_alone_grants_nothing`, `test_record_flag_alone_grants_no_sensitive_category`, `test_turning_recording_on_needs_the_privacy_acknowledgement`. | Met |
| AC14 | `test_records_commands_and_their_exit_codes` (all seven subcommands), `test_typing_the_id_confirms_a_delete`, `test_an_invalid_record_makes_list_exit_1`. | Met (POSIX) |

## QEMU

| ID | Evidence | Result |
|---|---|---|
| QAC1 | `test_choose_machine` selects all five machines (netduino2, netduinoplus2, mps2-an385, mps2-an386, mps2-an500); the real runs use netduino2. | Met; real engine runs only on netduino2 |
| QAC2 | The golden QEMU test asserts the recorded ELF SHA-256. | Met (Linux) |
| QAC3 | `test_launch_metadata_is_an_allowlist_with_masked_paths`; the golden QEMU test asserts only allowlisted launch keys, the `netduino2` machine and no host path. | Met |
| QAC4 | `test_qemu_record_keeps_every_uart_byte` through `-chardev file`; `test_qemu_semihosting_is_kept_apart_from_uart_and_diagnostics` (opt-in `semihosting-bytes`). | Met (Linux) |
| QAC5 | `test_gui_debug_session_restarts_and_stops_cleanly[qemu]`; golden QEMU `fault.none` reads GDB stops. | Met (Linux) |
| QAC6 | The golden QEMU test passes UART and fault assertions with the same evaluator. | Met (Linux) |
| QAC7 | `test_engine_choice_runs_through_sessions_and_leaves_nothing_behind`, `test_gui_debug_session_restarts_and_stops_cleanly[qemu]` (process group, ports and work folder gone), ENG-01 owner-death tests. | Met (Linux) |
| QAC8 | The golden QEMU test finalizes, reopens and checks the record offline. | Met (Linux) |
| QAC9 | The golden QEMU test: `capture_reasons.trace == "unsupported"`, no trace artifact, the trace assertion is `skip` ("this engine cannot capture it"); `test_records_view.py` shows unavailable capabilities. | Met |

## REN-01

The original criteria and R1–R7 are mapped in `../ci-49220944541/README.md`. They were
re-checked CURRENT on `91617c9` (`49235000396`) and `d20f260` (`49243788588`).

| ID | Evidence | Result |
|---|---|---|
| R1 | `test_two_recorded_renode_sessions_at_once_do_not_collide` | Met (Linux) |
| R2 | `test_a_renode_killed_while_running_leaves_a_finalized_crash_record` (`engine-crashed`, bounded redacted log summary) | Met (Linux) |
| R3 | `test_renode_lifecycle.py` (pinned archive reuse, modified-cache refusal, interrupted install); local retry with the official archive (`../m3-3c/managed-install.txt`) | Met; hosted installer coverage uses controlled archives |
| R4 | `docs/user-guide/renode.md`, built strictly by every docs job | Met |
| R5 | `test_renode_keeps_its_temporary_files_in_the_forgem_work_folder` | Met on Linux for supported path lengths; other systems stated, not claimed |
| R6 | `test_the_monitor_protocol_has_one_handler` and the shared client in the live sampler | Met |
| R7 | REN-07 binds `tests/test_real_simulation.py`, which passed in the pinned engine job of every run above; REN-07 stays VERIFIED | Met (Linux) |

## Platform results

* **Windows recording:** unavailable. It fails closed before anything runs
  (`test_windows_refuses_recording`, `test_windows_refuses_a_requested_recording_before_running`,
  `test_recording_is_unavailable_where_it_cannot_be_kept_safely`). Non-recorded simulation and
  debugging are unaffected. Hosted Windows jobs show every recording test skipped with this reason.
* **macOS:** portable tests pass in both hosted interpreters. Recording uses the POSIX backend
  there, but no native macOS engine run was made.
* **Linux:** real-filesystem confinement, including racing link swaps, and the real engines.

## Remaining limitations

* Native Windows and macOS real-engine runs and physical hardware are not verified.
* Windows recording fails closed; the handle-relative Windows backend was not implemented.
* Renode writes regular files, so its staging guard is polled and can overshoot between polls.
  The overshoot is counted as dropped and never stored. QEMU uses pipes with a hard ceiling.
* The Renode trace reader is test-only and is not shipped.
* The hosted engine job skips the FreeRTOS cases because the CMSIS-FreeRTOS pack is absent.
* The intermittent Windows event-loop stall (`tests/test_tool_discovery_async.py`) remains open.
* When the owned temporary path exceeds the socket-length allowance, Renode keeps the system
  temporary folder.
* QEMU real runs use netduino2 only; the other four machines are covered by selection tests.
* ADR 0003 (cross-source event model) stays Proposed; Phase 03 keeps clock domains separate and
  converts nothing.

## Outcome

Every criterion above is met within the platform scope stated in its row. VS-01 is VERIFIED
on hosted run `49251023736` at `e193931` for Linux engines and POSIX recording, and ADR 0011
is Accepted. REN-01 and REN-07 stay VERIFIED. No criterion is claimed for native Windows or
macOS engines or for physical hardware.
