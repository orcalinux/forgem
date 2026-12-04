# 0006 Independent capability contracts and contextual availability

**Status:** Accepted (Phase 02B milestone; ENG-01 remains IMPLEMENTING)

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
the existing message signal. Existing GDB panels still call the MI controller
directly and rely on their session guards and MI errors. Full panel migration is
not claimed by this milestone.

Phase 02B tests cover partial and specialized providers, invalid declarations,
missing dependencies, target/state changes, explicit refusal, GUI/CLI behavior
and existing real-engine workflows. Windows lifecycle fixtures, async health,
version negotiation, external attach, sampler shutdown and abrupt owner death
remain separate ENG-01 acceptance requirements; artifacts remain in CORE-02.
