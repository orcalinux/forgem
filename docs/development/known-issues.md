# Known issues

Open defects and gaps that a user can meet today. When one is fixed, delete the row in the same change
and update the [capability matrix](product-capabilities.md). Hardware that is not available here is listed
under [release readiness](release-readiness.md), not as a defect.

| Area | Issue | Effect on the user | Workaround | Next action |
|---|---|---|---|---|
| Simulation | Renode work folders created before this version stay in the temp folder | Disk use (about 160 KB each, a copy of the firmware) | `find /tmp -maxdepth 1 -name 'forgem-renode-*' -mtime +1 -exec rm -r {} +` | None: new sessions delete their own folder |
| Simulation | The IDE debug session keeps its own state names (starting, running, stopped, ended) instead of the engine `SessionState` | None visible; two vocabularies for developers | — | Drive `SessionState` from `ui/debug_session.py` (ENG-02 follow-up) |
| Debugging | Breakpoints cannot be set from the Disassembly listing | Address breakpoints need the Debug Console (`break *0x…`) | Type `break *ADDRESS` in the Debug Console | Breakpoint lane in the Disassembly panel |
| Search | Replace in Files is not one undo step across files | Undo restores each open file separately | Copies of every changed file are kept under `.forgem/backups` | Document-level transaction across open editors |
| Tool Manager | APT installs through `pkexec` have not been run end-to-end | A desktop without a polkit agent may fail at the prompt | Run the shown `apt install` command in a terminal | Manual run in a clean VM with GNOME and KDE |
| Security | Renode's GDB server and Monitor listen on all network interfaces (measured on 1.17.1); Renode has no bind-address option | While a Renode session runs, another computer that can reach this one could control the simulator and run commands as you | Use a trusted network or block the ports (the Output panel names them); or choose a QEMU board | SEC-02: upstream bind option, or a network-namespace relay |
| Simulator Manager | Renode downloads are checked by HTTPS only; QEMU archives are SHA-256 checked | Weaker integrity check for Renode | Install Renode from its official package | Pin Renode release checksums |
| Editor | Syntax highlighting has visual evidence only | A highlighting regression would not fail CI | — | Add a `CodeHighlighter` format test |
| Start page | Below about 900 px of window width the two-column body and the tool pills no longer fit | The start page scrolls sideways in a narrow window | Widen the window, or dock panels to the side | Stack the Recent projects column under Get started at narrow widths |
| Simulator | Only machines that Renode or QEMU model are simulated | Peripherals without a model read as zero or fault | Use a board with a model, or real hardware | Tracked per target in the [target reference](../reference/targets.md) |
| Help | On Debian 13 (Qt 6.8.2) under heavy CPU load, the `verify_help.py` check saw a light-theme screenshot report as loaded with no width, in 1 of about 11 runs. The image file is intact, nothing was blocked and the console was clean. A separate 90-navigation stress loop did not reproduce it | A screenshot in a Help page may show as broken until the page is reopened | Reopen the page | Reproduce outside the full verifier; until then the check stays strict and the run is repeated |
| Help | Qt WebEngine's renderer (Chromium) crashed intermittently on Debian 13 under heavy CPU load (exit code 5). Help now reloads the page by itself, and every stressed run since has passed. The cause inside Chromium is not known | A short flash while the page reloads | — | Re-check with the next Debian Qt WebEngine update |
