# Test execution report

Date: 2 December 2026. Commit: `0ba6ad2`.

## Local complete suite

| Measure | Observed result |
| --- | --- |
| Collected | 952 |
| Passed | 952 |
| Failed | 0 |
| Skipped | 0 |
| Collection errors | 0 |
| Elapsed | 574.66 s |
| Process exit | 0 |

Evidence: [collection](evidence/test-collection.txt), [full run](evidence/pytest-full.txt).
The initial audit recorded the pytest invocation as `.venv/bin/python -m pytest -q`.
The raw log stores the result and exit code, not the full shell wrapper/environment;
those original flags cannot be recovered from the log. This limitation is retained
rather than inventing an exact invocation. Collection, results and test definitions
establish which tests were available and that none skipped locally.

Environment: Debian 13, Python 3.13.5, Arm GCC 14.2.1, GDB 16.3, Renode 1.17.1,
xPack QEMU 9.2.4. The environment/package snapshots are in
[environment.json](evidence/environment.json) and [python-packages.json](evidence/python-packages.json).

## Real tools versus test doubles

| Suite | Coverage kind | What it establishes |
| --- | --- | --- |
| `test_real_simulation.py` (13 cases) | Real GCC, GDB, Renode/QEMU, FreeRTOS pack | Boot/check, task snapshots, UART, GPIO-register changes, QMP reconnect, fault/assert detection, GUI RTOS snapshot and normal cleanup |
| `test_breakpoints_real.py` (1) | Real GDB and simulator | Configuration synchronization, conditions, temporary/disabled/watchpoint behavior within test scope |
| `test_disassembly.py` (13 total) | Parser/widget tests plus one real GDB/QEMU test | Actual disassembly and instruction stepping; not 13 real-engine tests |
| `test_network_exposure.py` (5) | Command tests and real engine/listener checks | Loopback/private-netns behavior on this Linux host |
| `test_real_toolchain.py` (14) | Real GCC/binutils | Template builds/artifacts |
| `test_debugger_variables.py`, `test_checker.py` | Mixed unit, mocked and real-tool cases | Use individual test source to distinguish; no total real-engine count inferred |
| `test_gdb_controller.py`, `test_mi_parser.py` | Fake GDB/MI or parser fixtures | Protocol behavior, not simulator verification |
| `test_build.py`, `test_flasher.py`, parts of CLI/checker/stress | `fake_toolchain` and `tests/fixtures/fake_tool.py` | Argument/flow regressions; no physical hardware proof |
| `test_live.py` | Fake QMP/Renode/OpenOCD sockets and synthetic memory | Sampling/state/CSV behavior; not a hardware capture |
| `test_freertos_reader.py` | Synthetic GDB answers | Reader behavior and error handling |
| Editor/settings/UI tests | Production Qt widgets under tests | Functional/widget regressions; not native desktop certification |

The 952 passing tests include both kinds. Mocks are useful and are not counted as
real engine evidence. The actual Renode device cases are STM32F103C8, STM32F407VG
and nRF52832, using the nRF52840 platform mapping for the latter. QEMU FreeRTOS
cases use STM32F103C8/nRF52832 firmware on the selected generic machines; this is
not full vendor-peripheral emulation.

## Hosted CI at the audited revision

Read-only commands executed:

```text
gh run list -L 6
gh run view 46865989513 --json headSha,jobs
gh run view 46865989513 --log-failed
```

Run `46865989513` matches HEAD `0ba6ad286e9943fd97281c20b5774db482c89e44`.

| Job | Result |
| --- | --- |
| Ubuntu Python 3.10 / 3.12 | success / success |
| macOS Python 3.10 / 3.12 | cancelled / success |
| Windows Python 3.10 | **1 failed, 875 passed, 76 skipped**, 805.79 s |
| Windows Python 3.12 | **1 failed, 875 passed, 76 skipped**, 748.41 s |
| Offline documentation and rendering | success |

Both failures are `test_isolated_renode_plan_relays_its_ports_on_loopback`:
`ModuleNotFoundError: No module named 'fcntl'`, `forgem/engines/isolate.py:27`.
Evidence: [filtered CI log](evidence/ci-head-run.txt).
Cancelled macOS 3.10 is not a passing result. The filtered Windows logs do not
identify every skip reason; the test source contains missing-tool/platform gates.
The hosted workflow does not provision the simulator toolchain like this local host.

## Additional audit checks and probes

| Command/check | Outcome | Evidence |
| --- | --- | --- |
| `.venv/bin/python scripts/check_ui_contracts.py` | pass | `ui-contracts.txt` |
| Task registry validation / render consistency | 64 tasks valid | `task-queue.txt`, passing task-queue tests |
| Initial strict docs build | exit 1: new audit checkpoint outside nav | `docs-build.txt`; audit-caused |
| `NO_MKDOCS_2_WARNING=1 .venv-docs/bin/python -m mkdocs build --strict` | pass, exit 0; 1.36 s | `docs-build-final.txt` |
| Dark production-widget captures | exit 0 | `capture-dark.txt` |
| Light full capture | exit 1 at Help readiness wait | `capture-light.txt` |
| Light Help retry in isolated Xvfb profile | exit 0 | `capture-light-help-retry.txt` |
| Remaining light scenes | exit 0 | `capture-light-rest.txt` |
| `.venv/bin/python docs/audit/evidence/audit_probes.py` | Four cases reproduced (pack, helper, import emulation, Clean symlink) | `probe-results.json` |
| `.venv/bin/python docs/audit/evidence/verify_official_sources.py` | Official source metadata saved; failures retained | `official-sources.json` |
| `.venv/bin/python docs/audit/evidence/probe_monitor_bridge.py` | Both real engines accepted GDB monitor commands and returned output | `monitor-bridge-results.json` |
| `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q -rs -p no:cacheprovider tests/test_docs_site.py tests/test_docs_controls.py tests/test_task_queue.py` | 14 passed, 0 failed/skipped; 44.49 s; exit 0 | `final-docs-tests.txt` |
| `timeout 240 xvfb-run -a -s '-screen 0 1600x1000x24' .venv/bin/python scripts/verify_help.py --out docs/audit/evidence/help-verifier` | 404 checks, no failures, 0 lost replies, no renderer terminations; exit 0 | `help-verifier.txt` |

The capture retries record the exact scene commands. Some first-pass evidence
files lack a command header; those are preserved as received. Total capture output:
72 PNGs and one gutter-sequence JSON **per theme**, not 73 PNGs.

The pack and orphan probes use audit-owned temporary resources. The latter
confirmed a sleeping (`State: S`) child after disposal, not just a zombie PID;
its cleanup kills that child. The `fcntl` local probe emulates a missing POSIX
module and is not itself a Windows execution. Actual Windows failure evidence
comes separately from GitHub Actions.

The monitor probe used real compiled temporary firmware, the existing engine
adapters/session class and GDB/MI console path. Renode `monitor help` returned a
command list, and QEMU `monitor info status` returned
`VM status: paused (prelaunch)`. This verifies the forwarding mechanism, not every
engine-specific command or the Qt console interaction. It is additional audit
evidence, not included in the 952 pytest result.

Final artifact validation passed: 13 required reports, 72 feature records with valid
primary statuses/unique IDs, 61 Renode capabilities, 27 QEMU capabilities, 58 tool
entries and valid local Markdown links. The additional 14-test run overlaps the
full suite; it is not 14 additional unique test cases.

## Not executed or not proven

No physical flash/erase/debug, APT installation, reinstall of a real simulator,
Debian package install, HDL/Robot/SPICE workflow, event-based RTOS trace, security
scanner, dependency vulnerability scan, type/lint matrix or performance benchmark
was run in this audit. Missing implementations cannot acquire acceptance from
the general test suite. Screenshot capture and widget tests do not prove every
hover frame, OS-native menu, multi-monitor configuration, screen reader or DPI.

Audit findings remain unpatched; normal cleanup and safe ZIP-member tests did
not cover the newly reproduced edge cases. Those require targeted regression
tests in a later implementation change.
