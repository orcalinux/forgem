# Capabilities and verification boundaries

This page describes the implementation, not commercial-tool parity. Current
execution evidence belongs in the repository verification reports.

| Capability | Implementation | Verification boundary |
|---|---|---|
| C/C++/assembly editing, file icons, zoom | Available | Qt interaction tests and actual renders |
| Editor/project search and safe replace | Available | Temporary-project regression tests |
| GCC builds and uVision import | Available | Real toolchain/example tests; compiler-specific source may need porting |
| GDB/MI halted inspection | Available | Fake-protocol and real simulator tests |
| Breakpoint manager and panel | Source/function/address, condition, ignore, enable/disable, temporary and Run to Cursor | Real Arm GCC/GDB/QEMU; session IDs never persisted |
| Hardware execution and data watchpoint requests | GDB requests with explicit errors/pending state | QEMU execution/write-watchpoint test; physical resources and read/access modes unverified |
| OpenOCD / pyOCD hardware programming | Available backend | Physical board/probe validation required |
| Renode / QEMU simulation | Available for selected models | Simulator results are not board results |
| SVD register/field inspection | Available | Correct metadata and accessible target required |
| Memory inspection | Read-only block view | No general memory editor |
| Logic Analyzer | Software memory polling | Non-deterministic host timing; no hardware-grade edge guarantee |
| Visualization profiles and CSV | Available | Configuration differs from measurement data |
| FreeRTOS | Snapshot plus sampled identity graphs | Compatible kernel metadata; no complete object browser |
| ELF memory/symbol analysis | Available | Static allocation, not runtime heap/CPU/stack use |
| SWV / ITM / DWT / ETM | No verified acquisition pipeline | Planned, hardware-dependent |
| Coverage / exact scheduling timeline | Unavailable | Needs real trace/instrumentation |

## Professional-tool benchmark

The internal capability study compares ForgeM workflows with public documentation
for Keil MDK, IAR, SEGGER Embedded Studio, CLion and STM32CubeIDE. It is a planning
reference, not a parity claim. Advanced commercial trace integrations depend on
specific probes, cores and licenses; ForgeM must independently verify any equivalent.

Priorities: [product foundation and advanced roadmap](../development/roadmap.md).
For a reproducible workflow begin with [first firmware](../tutorials/first-firmware.md).
