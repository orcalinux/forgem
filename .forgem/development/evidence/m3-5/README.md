# M3.5 Assertions, golden workflows and the Session Records view

This checkpoint covers VS-01 AC7 to AC10, the GUI recording path and the QEMU criteria
QAC8 and QAC9. All runs use test-authored, deterministic firmware and evidence on Linux:
Renode 1.17.1, xPack QEMU 9.2.4-1, and Arm GNU Toolchain 14.2.Rel1 with its bundled GDB. No
physical probe and no native macOS or Windows engine is exercised. Recording fails closed
on Windows.

| Criterion | Verification |
|---|---|
| AC7 UART and trace assertions extend the Checker, follow the truncation rules and reproduce offline | `tests/test_assertions.py` (validation, the UART truncation matrix, lower-bound counts, binary patterns, missing evidence gives `skip`, partial and unreadable traces, `fault.none`, offline reproduction and mismatch detection). `tests/test_real_golden.py`: `test_golden_renode_run_passes_uart_trace_and_fault_assertions` and `test_golden_renode_fault_is_a_failed_assertion_and_reproduces_offline` use real Renode, GCC and GDB |
| AC8 finalize, close, reopen in the GUI and CLI, integrity check | `test_records_are_listed_and_reopened_with_an_offline_verdict`, `test_a_changed_artifact_shows_an_integrity_failure_and_no_verdict` and the `forgem records check` path of the golden tests |
| AC9 limits, retention, pinning and Q2 | `test_pinned_records_cannot_be_deleted_and_delete_asks_first`, `test_files_forgem_did_not_create_survive_a_delete`, the M3.1 store test `test_pinned_records_over_the_budget_refuse_and_are_kept`, and `test_a_refused_recording_offers_run_without_recording` (Tools › Check Project in Simulator offers Run Without Recording, runs nothing on Cancel and never asks again for a run already made without recording) |
| AC10 interrupted records are never successful | `test_an_interrupted_record_is_finalized_only_after_confirmation` and `test_a_truncated_record_is_never_shown_as_complete` |
| GDB value privacy | `test_without_the_gdb_values_grant_no_value_is_kept` (real engines) and the stricter `test_project_request_alone_does_not_grant_the_native_outputs`. Recording Settings requires the privacy acknowledgement (`test_turning_recording_on_needs_the_privacy_acknowledgement`) and leaves the project file byte-identical |
| QAC8 and QAC9 | `test_golden_qemu_run_passes_uart_and_fault_and_marks_trace_unavailable` finalizes, reopens and checks a QEMU record and keeps trace and peripheral logs marked unavailable |
| Responsiveness | `test_a_slow_review_never_stalls_the_window_and_stale_answers_are_dropped` keeps every event-loop gap under 0.25 s during a slowed review and discards answers for an older selection |
| Windows | `test_recording_is_unavailable_where_it_cannot_be_kept_safely` shows the fail-closed state |

## Local gates

Run on the exported tree `4c3a9147baf758d15ac116b7420a36b86ef9aecd` (the commit's source
and tests; this README and the gate logs were added afterwards) under `xvfb-run` with the
pinned real engines:

* `full-staged.txt`: 1,716 passed, 1 skipped (native Windows Job Objects).
* `records-view-final.txt`: `test_a_refused_recording_offers_run_without_recording` was added
  after that run; `tests/test_records_view.py` passed 12 of 12 on the committed tree.
* `docs-build.txt`: strict MkDocs build passed. `ui-contracts.txt`: no unreviewed patterns.
  `registry.txt`: 82 tasks valid and roadmap current.

`full-attempt1.txt` is the first full run, on tree `d4f397e`: 3 failed, 1,713 passed,
1 skipped. It is kept unchanged. The causes and corrections were:

1. `tests/test_settings.py` counted 135 commands. M3.5 registers two more
   (`tools.check_sim`, `tools.records`), so the count is now 137, as the same test was
   updated when earlier commands were added.
2. `tests/test_real_renode_capture.py` expected only a UART artifact from a run with no
   capture grant. M3.5 always keeps GDB stop locations, as the specification requires
   ("stop location and reason always; values only for expressions the user" allows). The
   test still requires no trace or peripheral log, and now also requires that the
   observations document holds no expression values.
3. `tests/test_task_queue.py` ran before the verifications whose sources M3.5 changes
   were marked STALE.

## Screens

`shots/` holds offscreen renders of the production dialogs in both themes: a passed and
pinned record, a truncated record, an engine crash, an interrupted record, the empty state
and Recording Settings. "Finalized" (the record) and the assertion verdict (the run) are
shown separately. Save in Recording Settings stays disabled until the sensitive-data
acknowledgement is checked.

Hosted acceptance is pending.
