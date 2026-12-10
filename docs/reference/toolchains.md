# Toolchains and probes

| Component | Role | Required when |
|---|---|---|
| Python 3.10+ | Application/CLI runtime | Always, unless bundled by a separate distribution |
| PySide6 6.5+ Widgets/SVG | Desktop UI | Running the IDE |
| Qt WebEngine | Standards-based Help rendering | Integrated Help |
| Arm GNU GCC and Binutils | Compile/link/convert/size | Building firmware |
| Arm-capable GDB | GDB/MI client | Debugging or simulator checks |
| OpenOCD | Probe/server/flash support | Selected OpenOCD backend |
| pyOCD | Alternative probe/server | Selected pyOCD backend |
| Renode / QEMU | Machine simulation | Simulator workflow |
| CMSIS packs | Vendor/device/kernel content | Project references those packs |

MkDocs, Material, Pymdown Extensions and Pygments are **build-time documentation
dependencies**. End users open the generated site without executing these tools.

**Tools → Tool Manager** detects every tool, runs it to confirm it works and shows its
version and owner. An explicit path in **Preferences → Toolchains** overrides
discovery; when that executable is invalid ForgeM says so and does not silently use another
installation. Discovery order: the executable chosen in Preferences, the toolchain folder (or
ForgeM's own tools folder for Renode/QEMU), absolute `PATH` entries, then well-known install
folders. `forgem toolchain` reports the same detection with each tool's checked version and
compatibility ([command line](cli.md#tool-health)).

!!! note "Version compatibility"
    The project metadata constrains affected PySide6 releases on older Python
    versions. Use the declared dependencies rather than mixing Qt libraries from
    pip and the system in one process. The Debian package uses distribution Qt
    modules consistently.

See [setup](../getting-started/toolchains.md) and the
[packaging dependency policy](../development/packaging.md).
