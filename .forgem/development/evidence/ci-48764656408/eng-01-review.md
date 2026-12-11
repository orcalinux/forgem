# ENG-01 acceptance review

The authoritative criteria are in `.forgem/development/tasks.json`. Every
criterion is judged against hosted run `48764656408` on the exact commit
`7945fe53d833ba21b9c177a8304096864a1eb87d`. The earlier runs named below cover
the parts that hosted runners cannot exercise again without the real tools. The
previous review (`ci-48701688000/eng-01-review.md`) left two gaps open: criterion
6 (synchronous filesystem discovery in the main window and the standalone About
dialog) and criterion 9 (POSIX health probes outside the guardian). Both were
fixed in `e81ec63` and are covered below.

| # | Registry criterion | Evidence | Holds |
|---|---|---|---|
| 1 | Typed SimulationEngine protocol and granular capability interfaces | `forgem/engines/contracts.py`, ADR 0006. `test_capability_contracts.py` and `test_capability_ui_cli.py` ran without skips on all six test jobs. | Yes |
| 2 | Session states CREATED..DISPOSED with tested transitions | `forgem/engines/session.py`. `test_engines.py` and `test_debug_lifecycle.py` ran on all six jobs. Windows skips only the POSIX process-group cases. | Yes |
| 3 | Registry, port allocation, timeouts, process cleanup | `forgem/engines/{registry,ports,session,guardian}.py`. `test_engines.py`, `test_foundation_safety.py`, `test_debug_lifecycle.py` and `test_owner_death.py` ran on all six jobs. Each OS mechanism runs on its own host. | Yes |
| 4 | Contract tests every adapter must pass | `test_capability_contracts.py` and `test_engines.py` cover typed operations, availability, malformed bindings and feature restrictions on all six jobs. | Yes |
| 5 | IDE debug session on the shared lifecycle with no blocking Qt GUI waits (ADR 0005) | `forgem/ui/debug_session.py`. The `test_debug_lifecycle.py` responsiveness, timeout, cancellation and late-reply cases ran with real native processes on all six jobs. | Yes |
| 6 | Asynchronous health checks and installed-version negotiation through the adapter contract | ADR 0007, `forgem/core/health.py`, `forgem/ui/health_model.py`. Since `e81ec63`, the main window, the standalone About dialog, the Start page and diagnostics get tool locations from the shared asynchronous discovery. On all six jobs, the 11 gate-based `test_tool_discovery_async.py` cases prove the window and the dialog are built before any search runs. | Yes |
| 7 | Attach to an external GDB server that ForgeM never stops or signals | `test_external_attach.py`: 27 portable cases on all six jobs. Real QEMU attach is local Linux only (run `48695776940` and `external-attach/`). | Yes |
| 8 | Live sampler stops without blocking the Qt GUI thread | `test_live_stop.py` and `test_live.py` ran on all six jobs. They include the torn-sample case added in `e81ec63`. | Yes |
| 9 | Engine process groups do not outlive an abruptly killed ForgeM (Windows: Job Object kill-on-close) | `forgem/engines/guardian.py`, `forgem/core/probe.py`. Since `e81ec63` POSIX version probes start under the guardian. `test_owner_death.py` kills ForgeM during a probe and during an engine session, and ran without skips on all six jobs. | Yes |
| 10 | All 29 formerly Windows-skipped debugger lifecycle cases pass natively on Windows 3.10 and 3.12 | No `test_debug_lifecycle.py` skip on either Windows job of this run, as in run `48675407640`. | Yes |
| 11 | Direct MI panel operations enforce the typed capability catalog checks | `test_mi_catalog.py` ran on all six jobs. Local real debugger group in `mi-catalog/`. | Yes |

## Decision

All eleven criteria hold on hosted evidence for the exact commit. ENG-01 moves to
**VERIFIED**, and CORE-02's dependency on it is satisfied.

## Disclosed limits (not acceptance criteria)

- Real Renode, QEMU, Arm GCC and GDB workflows were verified on local Linux only.
  Hosted runners skip them, and there is no native Windows or macOS real-engine
  run.
- There was no physical OpenOCD, pyOCD or J-Link attach and no flashing. The
  physical-probe capability rows remain declared, not verified.
- Tool Manager still looks up `apt-get`, `dpkg` and `pkexec` on `PATH` on the
  GUI thread to choose an install method. That is package-installation logic, not
  engine discovery, and it is tracked in `docs/development/known-issues.md`.
- GDB's raw Debug Console stays the explicit expert path outside the MI catalog.
- `PRODUCT_VISION.md` is authoritative while the original master directive is
  unavailable. Session artifacts remain with CORE-02.
