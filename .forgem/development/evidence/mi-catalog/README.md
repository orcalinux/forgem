# ENG-01 direct MI capability checks

10 December 2026. Local Debian 13 x86-64, Python 3.13.5, Qt 6.12.0.
Implementation and tests are identified by their normalized SHA-256 hashes on
parent `3f4d406477175d1ca2a8b0510999681a87b59ec9`. The full test execution used an isolated export with
tracked MkDocs configuration, the strict offline site built, and affected prior
verification entries marked STALE. Source and test hashes were checked against
that export. Final evidence validation runs separately after the manifest is
written; the tests that produced execution logs have no dependency on those logs.

| Execution | Result |
|---|---|
| New test file on parent `3f4d406` | 13 failed, 2 passed in 2.32s |
| MI catalog and breakpoint tests | 50 passed in 2.11s |
| Final real-tool and debugger group | 130 passed in 74.94s (0:01:14) |
| Full reviewed tree | 1344 passed, 1 skipped in 644.34s (0:10:44) |

The first full run (1343 passed, 1 skipped in 660.13s (0:11:00)) and 297-test focused run preceded the final
peripheral-write session guard. Their logs are retained as historical execution
artifacts. The parent-tree run includes failures from the missing checked API
and behavioral failures from requests reaching GDB despite unavailable capabilities.
The local skip requires Windows Job Objects. The real-tool group uses real Renode
1.17.1, QEMU 9.2.4, Arm GCC 14.2.1 and GDB 16.3 alongside debugger contract and
widget tests. The external QEMU attach test leaves the externally owned engine
running. No physical probe, board or flash operation was used. Hosted runners
verify fixture behavior independently of local real-engine evidence.

## Commands

```sh
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q -rfs -p no:cacheprovider
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q -rfs -p no:cacheprovider tests/test_mi_catalog.py tests/test_breakpoints.py
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q -rfs -p no:cacheprovider tests/test_real_simulation.py tests/test_breakpoints_real.py tests/test_disassembly.py tests/test_debugger_variables.py tests/test_external_attach.py
FORGEM_DOCS_ENV=<docs-env> bash scripts/build-docs.sh
.venv/bin/python scripts/check_ui_contracts.py
git diff --check
```

The two 1200 × 360 captures render existing debugger widgets with a controlled
incompatible GDB health result under Xvfb using an isolated `FORGEM_CONFIG_DIR`.
They show registers, call stack and memory in both Cobalt themes, and the
captured controller sent zero commands. `screenshots.txt` records the UI text.
`performance.txt` samples 2,000 calls per path with no MI I/O. It measures the
local elapsed time for an in-process catalog check, without measuring external
GDB or filesystem latency on another system.

## Changed source and tests

- `forgem/engines/contracts.py`
- `forgem/engines/debugger.py`
- `forgem/ui/analyzer.py`
- `forgem/ui/breakpoint_manager.py`
- `forgem/ui/debug_session.py`
- `forgem/ui/debug_views.py`
- `forgem/ui/main_window.py`
- `tests/conftest.py`
- `tests/test_breakpoints.py`
- `tests/test_breakpoints_real.py`
- `tests/test_debugger_variables.py`
- `tests/test_disassembly.py`
- `tests/test_mi_catalog.py`
- `tests/test_product_foundation.py`
