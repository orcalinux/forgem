# Engineering roadmap

Future work is separate from currently available user features.

## A — Product foundation

Shared commands and shortcuts, contextual Help, documentation, diagnostic
information, component contracts and distribution verification. Keep expanding
regression protection and real rendering evidence.

## B — Existing instrument quality

Improve supported signal workflows, profiles, SVD safety, read-only memory,
FreeRTOS snapshots and clear sampled/estimated provenance. Never add competing
hardware polling in a view.

## C — Analysis

Static ELF sections and symbols are available. Planned work includes comparable
build history, linker-map ingestion, recorded-data import, multi-cursor/trigger
workflows, manual ranges, grouped lanes, callgraph analysis and RTOS object adapters.
Runtime CPU/heap/stack metrics require genuine data sources or instrumentation.

## D — Hardware trace

There is no verified ForgeM SWO/ITM/DWT/ETM acquisition and decoding pipeline.
Support depends on core resources, target routing, probe, transport, firmware and
host tooling. Implement capability queries with unknown/unavailable states first.

Before advertising trace, implement recorded packet models with timestamps,
overflow provenance and deterministic decoder tests, then validate a real
target/probe adapter. Correlate against the matching ELF. Test disconnects,
resets, dropped data, long captures and transport load.

ETM requires different acquisition hardware and decoding work from memory polling.
Full scheduling trace, execution coverage and exact profiling cannot be inferred
from occasional snapshots.
