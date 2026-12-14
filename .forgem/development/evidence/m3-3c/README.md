# M3.3c Renode lifecycle

Local Debian 13, Python 3.13, Renode 1.17.1, xPack QEMU 9.2.4-1 and Arm GNU Toolchain 14.2.Rel1 with its bundled GDB.
Tests use deterministic, test-authored firmware and isolated projects and configuration.

| Criterion | Result and evidence |
|---|---|
| R1 | Two recorded Renode checks ran concurrently with distinct GDB and Monitor ports, owned work and temporary directories, independent UART output, and verified record integrity. `tests/test_real_renode_lifecycle.py`. |
| R2 | SIGKILL during emulation yielded `engine-crashed`, signal 9, a finalized record, and verdict `fail`. The diagnostic tail is allowlisted and bounded. Focused tests cover secret-like and arbitrary private values, malformed manifest fields and the text CLI. |
| R3 | `managed-install.txt` captures a real Renode archive retry. The archive passed its checksum, a test interrupted before unpacking, and the next install verified it again, extracted it and ran the binary. `r3-install-before.txt` preserves the failure of the retry cases against the earlier implementation. Focused tests also exercise a modified cache and cancellation. |
| R4 | The new Renode guide is accessible through the normal offline Help UI. Strict MkDocs, 21 focused docs and gutter tests, 404 Help DOM checks, and dark and light visual checks at 1360 × 900 passed. |
| R5 | The real Linux child inherited a private `TMPDIR` and created its Renode and .NET temporary entries there. ForgeM removed its own work directory. `tmpdir-before.txt` and `tmpdir-after.txt` preserve the before and after probe. Long-path fallback is tested without an engine. |
| R6 | The shared Monitor client retains its M3.3b evidence in `../ci-49206151076/` and `../ci-49214437288/`. |
| R7 | `real-engines-r7-local.txt` records 99 passing real-engine and capture regressions, including the REN-07 GDB/simulator cases. This focused run preceded the final diagnostic redaction tightening. |

`real-lifecycle-run1-failed.txt` and `real-lifecycle-run2-failed.txt` preserve the failures
from initial test development. The containment fixture first inherited pytest's long
temporary directory. A later attempt checked the wrapper arguments instead of the actual
child environment. The fixture now supplies a short private root and inspects just the
child's `TMPDIR` on Linux. The crash test expects the already-defined `fail` verdict.

`full-before-help-icon-failed.txt` preserves the first full regression result.
The new Renode Help page lacked a semantic icon, so the Help icon contract failed.
The page now uses a shared icon.

The corrected staged source (`58a7668791254cf8535f1f6182dd98e5ded5a716`) passed
1,624 tests with one native Windows Job Object skip. That run used Debian's Arm GCC
14.2.1 and GDB 16.3, with managed Renode and QEMU. A separate run of all three
lifecycle cases passed with the official Arm GNU Toolchain 14.2.Rel1 and its
bundled GDB (`real-lifecycle-pinned-staged.txt`). Strict docs, the 82-task registry
check, UI contracts and all 404 rendered Help checks passed on the staged source.
The staged tree excluded the user's audit files.

The real lifecycle tests are included in the pinned Ubuntu job. This milestone requires
hosted completion and independent evidence validation before REN-01 becomes VERIFIED.
Native Renode on Windows and macOS, and all physical hardware workflows, are outside
this evidence. Windows recording continues to fail closed.
