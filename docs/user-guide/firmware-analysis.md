# Firmware memory analysis

Build with ++f7++, then choose **Build → Firmware Memory Analysis**.
ForgeM reads the active target's actual 32-bit little-endian Arm ELF. No target
connection is required. Missing or incompatible artifacts are reported.

![Section analysis](../assets/screenshots/firmware-analysis-dark.png#only-dark)
![Section analysis](../assets/screenshots/firmware-analysis-light.png#only-light)

## Interpret static allocation

Region bars use known device metadata. Section rows show allocation, runtime/load
addresses and byte sizes. `.data` consumes both load storage and runtime RAM.
`.bss` and other NOBITS sections reserve runtime memory without load-image bytes.
Unknown regions remain unknown; ForgeM does not invent capacity.

```mermaid
flowchart TB
    subgraph Flash
        T[Instructions and constants]
        D[Initial .data bytes]
    end
    subgraph RAM
        R[.data working storage]
        B[.bss zero-initialized storage]
        H[Represented heap / stack reservations]
    end
    D -->|Startup copy| R
```

Search and sort symbols by size to find large functions and global objects. Export
saves the artifact analysis as JSON.

![Symbol sizes](../assets/screenshots/firmware-symbols-dark.png#only-dark)
![Symbol sizes](../assets/screenshots/firmware-symbols-light.png#only-light)

!!! note "Static allocation is not runtime measurement"
    Linker-script heap/stack reservations count when represented in allocated
    sections. This does not measure runtime heap use, worst-case stack depth,
    CPU load or execution coverage.

Build trends, linker-map parsing and static callgraph stack analysis remain on the
[roadmap](../development/roadmap.md).
