# Troubleshooting

Start with the first actionable error in Build, Output or Debug Console.
**Help → About ForgeM → System → Copy Diagnostic Information** reports detected
versions without environment variables, project data or tool paths.
From a terminal, `forgem doctor --redact` prints one report of tool health,
simulation engines and the device database; add `--json` for a machine-readable
copy. See [Command line](../reference/cli.md#installation-report).

| Problem | Check |
|---|---|
| Compiler not found | **Tools → Tool Manager**: install or repair Arm GNU Toolchain and binutils; check **Preferences → Toolchains** folder and prefix; restart after PATH changes |
| Probe not detected | Power, cable, permissions/drivers, interface script and compatible target |
| OpenOCD connection fails | Interface/target scripts, transport, adapter speed, port conflicts and server output |
| Target will not halt | Reset wiring, power and low-power/debug configuration |
| Missing symbols | Current Debug build and matching active ELF |
| Optimized-out variable | `-Og`, retained objects and stable storage; locals may have no live address |
| Missing SVD | Load a matching vendor SVD or set it in Project Options |
| Register skipped | Write-only, read side effects or unsafe aligned neighbor; inspect metadata before bypassing |
| Signal rejected | Use supported global/static/SVD expression or typed address; build first |
| Analyzer disconnected | Start an OpenOCD/Renode/QEMU session with a live-memory channel |
| Sample rate too low | Requested rate is not guaranteed; reduce signals/rate and transport load |
| Profile cannot load | Matching ELF/SVD and valid expressions; invalid profiles do not replace current setup |
| FreeRTOS unavailable | Compatible kernel symbols, list/TCB layouts and readable stack metadata |
| Memory inaccessible | Halt; check address, length and target permissions; MMIO may have side effects |
| Layout lost | View → Reset Layout to Default |
| Help says docs missing | Source checkout: run `scripts/build-docs.sh`; installed package: verify resources |
| Help engine unavailable | Install the matching PySide6 WebEngine module; fallback opens the generated site in a browser |

??? tip "Before reporting an issue"
    Record ForgeM version, OS, backend and reproducible steps. Distinguish simulator
    behavior from physical hardware. Review logs for private paths or data before
    attaching them. [Report an issue](https://github.com/orcalinux/forgem/issues).

See [tool setup](../getting-started/toolchains.md),
[search recovery](../user-guide/find-replace.md#replace-across-files) and
[target requirements](../reference/targets.md).
