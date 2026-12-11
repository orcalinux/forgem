# ENG-01 acceptance review

The authoritative criteria are in `.forgem/development/tasks.json`. This
review records evidence for their current implementation scope. ENG-01 remains
**IMPLEMENTING** as directed. No packaging or physical-hardware release is
certified here.

| # | Registry criterion | Evidence and scope |
|---|---|---|
| 1 | Typed SimulationEngine protocol and granular capability interfaces | `forgem/engines/contracts.py`, ADR 0006, `test_capability_contracts.py` and `test_capability_ui_cli.py`. Separate firmware, debug and test-only specialized implementations. Phase 02B hosted run `47234565722`. |
| 2 | Session states CREATED..DISPOSED with tested transitions | `forgem/engines/session.py`, `test_engines.py`, `test_debug_lifecycle.py`; native lifecycle run `48675407640` and current hosted regression matrix. |
| 3 | Registry, port allocation, timeouts, process cleanup | `forgem/engines/{registry,ports,session}.py`, `test_engines.py`, `test_foundation_safety.py`, `test_debug_lifecycle.py` and `test_owner_death.py`. Native OS mechanisms are tested on their applicable hosts; real-engine cleanup is local Linux. |
| 4 | Contract tests every adapter must pass | `test_capability_contracts.py`, `test_engines.py` and adapter fixtures cover typed operations, target and environment availability, malformed bindings and feature restrictions. Physical probes require separate end-to-end tests. |
| 5 | IDE debug session on shared lifecycle without blocking Qt GUI waits | ADR 0005, Phase 02A, `test_debug_lifecycle.py`. Qt shutdown, timeout, cancellation and late replies are exercised with real native processes. |
| 6 | Asynchronous health and installed-version negotiation through adapter contract | ADR 0007 and Phase 02C run `48669715436` on `5441643`, plus the native health/probe tests in the current matrix. Tool Manager does discovery in its worker. Main-window path resolution and the standalone About fallback still perform synchronous filesystem-only discovery. `installed_version()` has no GUI caller. |
| 7 | External GDB attach leaves the external server alive | Run `48695776940` on `3f4d406` and 27 portable tests in the current matrix. On Linux, real GDB attached to the same real external QEMU twice, loaded symbols and read a variable at a breakpoint, then left QEMU running. Localhost is the supported attach boundary. |
| 8 | Non-blocking Logic Analyzer and live graph stop | `test_live_stop.py`, combined hosted run `48685056768` and the current matrix. Controlled transport delay tests prove Qt event processing. Local real live-memory workflows exercise the side channel. |
| 9 | Owned engine groups stop after abrupt owner death | Guardian tests hit Linux/macOS process groups and the Windows kill-on-close Job Object. Run `48685056768` and the current matrix cover real engine/helper/listener lifetimes and unrelated-process preservation. A POSIX health probe is outside the guardian. |
| 10 | All 29 formerly skipped lifecycle tests pass natively on Windows 3.10/3.12 | All 29 ran without skips on both Windows versions in run `48675407640`; the same tests ran on macOS and Ubuntu. The current matrix also ran all 29 cases on every test runner. |
| 11 | Direct MI panel operations enforce typed catalog checks | The current implementation `9241c545745e554da55cf997c852e0b6f1d66dd8` and run `48701688000` cover 15 focused tests on every OS/Python pair. Local Linux additionally ran the real debugger regression group and inspected both Cobalt themes at 100% and 150%. |

Run `48701688000` tests implementation `9241c545745e554da55cf997c852e0b6f1d66dd8`. This review and
the imported logs are later evidence. The full local implementation run
collected 1,345 tests, with 1,344 passed, zero failed and one Windows Job Object
skip. The 130-test debugger group includes real Renode, QEMU, GCC and GDB;
hosted jobs use portable process fixtures for engine-dependent lifecycle paths.

## Remaining verification boundaries

- No physical OpenOCD, pyOCD or J-Link attach, and no hardware flashing.
- Hosted real-engine cases skip when the installed tools are unavailable.
- GDB's raw Debug Console is the explicit expert command path. The MI catalog
  check applies to typed panel operations and the breakpoint manager.
- `PRODUCT_VISION.md` is authoritative while the original master directive is
  unavailable. Session artifacts remain in CORE-02, which depends on ENG-01.
