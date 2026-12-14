# M3.4 Renode trace and peripheral capture

This checkpoint covers VS-01 AC6 and the configuration provenance portion of AC3.
The tests use test-authored firmware on Linux with Renode 1.17.1, Arm GNU Toolchain
14.2.Rel1 and its bundled GDB. No physical probe or native macOS or Windows engine
is exercised by these tests.

| Claim | Verification |
|---|---|
| Capture requires a shared request and a local or invocation grant | `test_project_request_alone_does_not_grant_the_native_outputs` |
| Recorded runs use owned Renode configuration and disclose changes before launch | `test_renode_capture.py` and the real capture fixture |
| The trace remains raw binary and carries its instruction-order clock | `test_raw_trace_and_named_peripheral_log_keep_their_clocks` reads it with the official release's test-only reader |
| Named peripheral access lines retain the virtual and host wall-clock fields | The same real capture test checks the stored bytes and provenance |
| A staging ceiling or engine crash leaves incomplete evidence | `test_native_trace_that_hits_the_staging_ceiling_is_incomplete` and `test_a_crash_finalizes_without_claiming_a_complete_trace` |

The first real-engine attempt used continually executing firmware. It hit the
capture limit during the complete-trace case. That workload remains in the
overflow fixture. The complete-trace case now emits eight GPIO pulses and waits
for an interrupt. The next attempts failed to flush after reconnecting to the
Monitor. The final capture keeps the original connection open and confirms
`pause` before disabling tracing and peripheral logging. The failed attempts and
the diagnostic Monitor probe are retained alongside the passing focused result.

Renode writes regular files. The staging guard polls them and can overshoot
between polls. The recorder counts overflow and marks the artifact incomplete.
The trace reader is used only in tests. Peripheral clocks are kept as emitted
and no host-to-virtual conversion is inferred.
