# Architecture decisions

Each record states one decision, why it was taken and what it costs. A record is
**Accepted** when the code follows it and a test checks it, and **Proposed** when
the decision is made but the code does not exist yet.

| Record | Status | Checked by |
|---|---|---|
| [0001 Modular monolith with one-way layers](0001-modular-monolith.md) | Accepted | `tests/test_architecture.py` |
| [0002 Simulation engines behind adapters](0002-engine-adapters.md) | Accepted | `tests/test_engines.py`, `tests/test_real_simulation.py` |
| [0003 One event model for traces and instruments](0003-event-model.md) | Proposed (M4.1 hosted-accepted) | event-core tests and run `52757385220`; design in the [Phase 04 specification](../development/phase-04-specification.md) |
| [0004 Workspace trust for project-supplied code](0004-workspace-trust.md) | Accepted | `tests/test_trust.py` |
| [0005 The IDE debug session runs on the shared session lifecycle](0005-debug-session-lifecycle.md) | Accepted | `tests/test_debug_lifecycle.py`, `tests/test_engines.py` |
| [0006 Independent capability contracts and contextual availability](0006-granular-capabilities.md) | Accepted | `tests/test_capability_contracts.py`, `tests/test_capability_ui_cli.py`, `tests/test_real_simulation.py` |
| [0007 Asynchronous installed-tool health and version negotiation](0007-engine-health.md) | Accepted | `tests/test_health.py`, `tests/test_health_integration.py`, `tests/test_probe.py`, `tests/test_versions.py`, `tests/test_discovery_precedence.py` |
| [0008 One command catalog for the GUI, the palette and the CLI](0008-command-catalog.md) | Accepted | `tests/test_commands.py`, `tests/test_health_integration.py` |
| [0009 One shared owner for workspace state and session artifacts](0009-workspace-state.md) | Accepted | `tests/test_workspace.py`, `tests/test_workspace_ui.py` |
| [0010 Per-device support levels and data-only board packages](0010-device-support-and-boards.md) | Accepted | `tests/test_boards.py`, `tests/test_device_support.py` |
| [0011 Session records: opt-in, lossless, local engineering evidence](0011-session-records.md) | Accepted | `tests/test_records.py`, `tests/test_recording_config.py`, `tests/test_assertions.py`, `tests/test_records_view.py`, `tests/test_real_records.py`, `tests/test_real_golden.py` |

To add a record, copy the shape of an existing one: Context, Decision,
Consequences, and how the decision is checked. Number records in order and never
reuse a number; a replaced decision gets a new record that links back.
