# 0006 Independent capability contracts and contextual availability

**Status:** Accepted (Phase 02B milestone; ENG-01 verified in hosted run 48764656408)

## Context

`SimulationEngine` combines executable discovery, targets and firmware planning.
Its flat enum says what an adapter declares but cannot explain installed, target
or session availability. The registry rejects non-firmware engines. Reset and
live-memory selection depend on engine names in the debugger. Target Capabilities
calls the full planner on the GUI thread, including isolation probing and temporary
folder creation, only to produce an informational row.

## Decision

Keep `SimulationEngine` and `capabilities()` as compatibility interfaces for the
existing firmware workflows. Split identity, discovery, target discovery and
firmware planning into independent protocols. Extend the existing registry to
accept capability providers without requiring firmware or GDB.

Use independent typed operational contracts for existing firmware planning,
GDB endpoints, reset command selection, live memory, and GDB/MI execution,
breakpoints, memory, registers, variables and disassembly. Bind capabilities to
real services; do not duplicate MI logic or session ownership. Labels describing
model fidelity and installation remain informational declarations, not methods.

A catalog validates unique identifiers, protocol implementations and supported
service bindings. Each result separates upstream support, adapter support,
environment, target and session availability, with explanations. Unknown facts
fail closed. Declarations contain no verification claims. Catalogs are immutable
snapshots, recomputed when context changes, without process launches or network
probes. Runtime structural checks cannot prove Python method signatures or engine
behavior; contract and real-engine tests remain necessary.

Engine-specific capabilities use namespaced identifiers and their own protocols.
Future analog, RTL, waveforms, sensors and trace providers add such contracts
when implemented; no empty production adapters are introduced. Test-only
providers demonstrate these categories. Version negotiation and asynchronous
health will supply contextual facts later; executable detection alone does not
establish an installed build's runtime capabilities.

## Consequences and validation

The same registry still selects firmware simulators in preference order and the
same SimulationSession owns processes, ports and helpers. GDB remains independent
of simulator category. GUI actions and CLI output use the shared availability
model; unavailable operations raise an explicit error before sending a command.
Physical target compatibility remains unknown until a connection actually succeeds.

Catalog `require()` checks are contextual prerequisites, not durable authorization.
Consumers must obtain a fresh catalog immediately before a request. DebugSession
does so for run/halt/step/reset and live transport selection; stale GUI snapshots
cannot enable those requests. Reset and execution refusals are reported through
the existing message signal.

Debug panels reach GDB only through `DebugSession.mi`, a `CheckedDebugger`
(`forgem/engines/debugger.py`). Each request maps to the capability whose
contract declares its method and is checked against a fresh catalog when it is
made; frames and GDB variable objects belong to `VariableInspection`. A refused
request is never sent: its callback receives an MI error naming the capability
and reason, delivered on a later event-loop turn and dropped if the session
object is gone. Releasing a variable object (`var_delete`) touches no target, so
it is checked against every fact except the session state. The session's own
channel (`DebugSession.ctl`) remains for startup, execution control after its
own catalog check, and teardown; a source test keeps other UI modules off it.
The breakpoint manager also holds that channel, for GDB's breakpoint
notifications, but checks each request it sends: inserts, updates, deletes and
listings against `breakpoints`, and Run to Cursor's continue against
`execution`. A refusal reaches the breakpoint as an error and is never sent.
Installing the saved breakpoints while the session is still starting is the
session's own step after GDB connects. It checks engine, adapter and installation
facts before the session publishes a halted target. Peripheral-register writes
also bind confirmation, submission and completion to the same session generation.
The check costs about 50 µs per request on the GUI thread
(`.forgem/development/evidence/mi-catalog/`).

Phase 02B tests cover partial and specialized providers, invalid declarations,
missing dependencies, target/state changes, explicit refusal, GUI/CLI behavior
and existing real-engine workflows. Windows lifecycle fixtures, async health,
version negotiation, external attach, sampler shutdown and abrupt owner death
remain separate ENG-01 acceptance requirements; artifacts remain in CORE-02.
