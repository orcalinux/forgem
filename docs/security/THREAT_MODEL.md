# Threat model

ForgeM is a desktop application. It runs as you, with your files, and starts other programs
as you: GCC, GDB, OpenOCD, pyOCD, Renode and QEMU. This page lists where content that you
did not write can make those programs do something, what ForgeM does about it, and what it
does not do yet. Every statement is checked in code or measured; open items have a queue task.

Last reviewed: 2026-12-10 (ForgeM 0.4.0, Renode 1.17.1, QEMU 9.2.4, Python 3.13, expat 2.9.0).

## Assets and attackers

**What is worth protecting:** your user account (anything that runs as you can read your files
and keys), your source code and firmware, the boards connected to this computer, and the
computer's network.

**Who could attack:** the author of a project, example or CMSIS pack you download; someone
who can change a download on its way to you; someone on the same network while a simulator runs.

ForgeM does not defend against code you choose to run: the firmware runs on a board or in a
simulator, and a build compiles exactly what the project says.

## Boundaries

| # | Boundary | What could go wrong | What ForgeM does | Status |
|---|---|---|---|---|
| 1 | Opening a project or Keil `.uvprojx` | A project is JSON/XML data. Opening it runs nothing. | Projects are parsed as data only. | Verified (`test_project_files.py`, `test_trust.py`) |
| 2 | Building | Compiler and linker options can run or load other programs: `-wrapper`, `-fplugin`, `-B`, a spec file from the project, `@file`, `--ld-path`, linker plugins. | **Workspace trust**: ForgeM lists these and asks before the first build. The answer is stored in your settings, never in the project. | Verified (`test_trust.py`) |
| 3 | Downloading, debugging with a probe | OpenOCD scripts are Tcl programs, and OpenOCD searches the current folder (the project) before its own scripts. pyOCD automatically runs `pyocd_user.py` and reads `pyocd.yaml` from the project folder. Probe `extra_args` reach the tool unchanged (`-c`, `--script`). | The same trust question lists project scripts, OpenOCD names shadowed by a project file, pyOCD user files and probe arguments. | Verified (`test_trust.py`) |
| 4 | GDB | `.gdbinit` files and `*-gdb.py` auto-load scripts. | GDB is started with `-nx`. GDB's default auto-load safe-path refuses scripts next to the ELF. | Verified in code (`debug_session.py`, `checker.py`) |
| 5 | Renode simulator | **Renode opens its GDB server and its Monitor on every network interface.** The Monitor runs commands such as `python` and `PyDevFromString`, and GDB's `monitor` command reaches it. Someone who can reach this computer could run code as you while a Renode session runs. | ForgeM generates the Renode script itself and uses only Renode's own platform files. Renode has no option to listen on localhost only, so ForgeM starts it in a private user and network namespace (`forgem/engines/isolate.py`, no privileges needed) and relays its two ports to 127.0.0.1. The wrapper fails closed: if the namespace cannot be created it starts nothing. Where the system forbids such namespaces, the plan says so up front and the session output and `forgem check --simulate` name the exposed ports and the reason. | Mitigated where namespaces are allowed (SEC-02); measured with real Renode by `test_network_exposure.py` |
| 6 | QEMU simulator | Remote control of QEMU through QMP or GDB. | GDB and QMP listen on `127.0.0.1` only; the QEMU monitor is disabled (`-monitor none`). | Verified (`test_network_exposure.py`) |
| 7 | Tool downloads | A changed download runs as you once installed. | ForgeM pins in the repository the SHA-256 of each QEMU (xPack 9.2.4-1, since M3.1) and Renode release it installs, and refuses a mismatching archive before unpacking. A version without a pinned checksum is not downloaded. Nothing is compared against a checksum fetched from the release page. Archive members that would escape the install folder are refused, and tar extraction uses Python's extraction filter. | `test_install_qemu_checks_sha`, `test_renode_download_must_match_its_pinned_checksum` and real installs; path checks: `test_tool_manager.py` |
| 8 | CMSIS packs | A pack is a ZIP file from the pack's publisher. Its own metadata (vendor, name, version) chooses where it is installed, and a reinstall replaces what is there. Before 2026-12-02 a version such as `../../x` made ForgeM delete and replace a folder outside the pack store (audit finding FND-01). | Entries that would escape the pack folder are refused, including Windows drive, UNC and backslash forms. Vendor, name and version must each be one portable path component (`forgem/core/paths.py`). Every level below the pack store (vendor, name, version and the pack's contents) is checked for symbolic links and Windows reparse points. The store itself (`~/.config/forgem/packs`) may be a link you made, for example to another disk; pack metadata cannot choose or change it. ForgeM replaces only a folder that carries its own `.forgem-pack.json` ownership record; it extracts into a staging folder and swaps it in, restoring the previous installation if any step fails. Installs are serialized by a lock. The pack index and packs are fetched over HTTPS without signatures, because the CMSIS-Pack format has none. Packs are data: ForgeM runs no script from a pack. | Verified locally (`test_foundation_safety.py::test_pack_*`, `test_devices_packs.py`). A same-user process racing the install is not defended (SEC-03) |
| 9 | XML (SVD, PDSC, `.uvprojx`) | Entity-expansion ("billion laughs") and external entities. | Python's ElementTree does not resolve external entities, and expat 2.4.1 or later limits entity amplification. The bundled Python uses expat 2.9.0. | Verified by version; no project-specific test |
| 10 | Network | ForgeM sending your code anywhere. | ForgeM uploads nothing. It contacts the network only when you install a tool or download a pack. | Verified in code |
| 11 | Folder check (Check projects) | Builds every project in a folder you pick. | One trust question lists every project in the folder that needs trust. The answer covers that run only. | Verified (`test_trust.py`) |
| 12 | Extensions | Plugins would run inside ForgeM. | ForgeM has no plugin system yet. When it has one, an in-process Python plugin is code you run, not a sandbox (EXT-01). | Not applicable yet |
| 13 | Clean and Rebuild | Before 2026-12-02 Clean deleted an output folder named by the project and followed a symbolic link inside it, so a project could make Clean delete files outside itself (audit finding FND-07). | A build records the files it generated in `.forgem-artifacts.json`. Clean and Rebuild delete only recorded files, inside the project's own output folder, and refuse linked, escaping, unrecorded or external locations with an error instead of continuing. An output folder outside the project still builds but is never cleaned automatically. The Makefile `clean` target calls the same code. | Verified locally (`test_foundation_safety.py::test_clean_*`, `test_rebuild_refuses_unsafe_cleanup_before_running_tools`) |
| 14 | Simulator helper processes | An engine can start helpers and exit first; before 2026-12-02 disposal then skipped the process group and a helper could keep running (audit finding FND-03). | On Linux and macOS a session keeps the leader unreaped until cleanup (Linux: `waitid` with `WNOWAIT`; macOS: a kqueue `NOTE_EXIT` filter; a POSIX system with neither refuses to start an engine; macOS reports EPERM from `killpg` when every member left is a zombie, which the session treats as nothing left to signal), so the process-group ID cannot be reused, then sends SIGTERM and SIGKILL to the whole group even after the leader exited. Processes outside the group are never signalled. On Windows a Job Object with kill-on-close owns the engine and its helpers (`forgem/engines/windows_job.py`). Since ENG-01 (ADR 0005) the IDE debug session's GDB server (simulator, OpenOCD or pyOCD) runs in the same session; before, it was a `QProcess` that reaped the leader as soon as it exited and had no Job Object. | Linux verified locally with real helper processes that ignore SIGTERM (`test_disposal_kills_helpers_after_leader_exit`, `test_ready_timeout_cleans_the_whole_session`). Hosted run `46910279417` on `6d618fd` ran the native Windows Job Object test without failure on Windows 3.10 and 3.12 and exposed the missing `waitid` on macOS (fixed with the kqueue watch). Hosted run `46933971980` on `f9c95f1` passed the kqueue watch, `killpg` EPERM handling and every POSIX orphan-cleanup test natively on macOS 3.10/3.12, and the Job Object helper test on Windows 3.10/3.12. IDE path: `tests/test_debug_lifecycle.py` checks that the server's helper is gone after stop, crash, failed start and failed connection, and that unrelated processes and an external listener survive (local Linux; hosted run `47068830505` on `cf37235` passed them natively on Ubuntu and macOS 3.10/3.12 and the Job Object test on Windows 3.10/3.12, where the POSIX-only lifecycle tests skip) |
| 15 | Tool health and version probes | ForgeM asks tools for their version and supported features. A program planted in a workspace, or a tool that emits terminal escapes, floods output or hangs, could run unintended code or disrupt the IDE. | Discovery uses explicit Settings paths, ForgeM-managed installations and absolute PATH entries outside the untrusted workspace. Invalid configured paths are reported. Probes use argument arrays, a neutral working directory, closed terminal input, cancellation and a deadline. On POSIX, cleanup signals the owned group before reaping the leader. On Windows the guarded launcher must join a kill-on-close Job Object before starting the tool. Output is capped at 64 KiB, terminal controls are removed, environment keys are hashed and CLI diagnostics can redact home paths. Unparsable versions remain unknown. | Linux regression evidence in `test_probe.py`, `test_health.py`, `test_health_integration.py` and `test_discovery_precedence.py`. Native Windows probe verification pending. See ADR 0007. |
| 16 | Attaching to an external GDB server | A GDB server can read and write files on this computer through GDB's File-I/O protocol, and the server address comes from the project file. A project could point GDB at a server on another machine. ForgeM could also stop or signal a server it does not own. | Attach mode accepts only loopback hosts (`localhost`, `127.0.0.0/8`, `::1`) and ports 1–65535. Any other host or port is refused before GDB starts, so a remote server must be forwarded to a local port deliberately, for example through an SSH tunnel. Debugging still asks the workspace trust question first. ForgeM creates no engine session for an attached server: it never starts, stops or signals that server and reserves no port. Stop and application close end only GDB. A server listening on this computer is trusted as much as one you started yourself. | Verified (`test_external_attach.py`, including a real QEMU attached twice and still running) |
| 17 | Workspace state (`.forgem/session.json`) | A project folder can arrive with its own `.forgem/session.json`. Before CORE-02 (2026-12-11) ForgeM wrote that file in place and followed a symbolic link, so a project that shipped it as a link could make ForgeM overwrite another file you can write; unreadable content was replaced without notice. | `forgem.core.workspace` (ADR 0009) reads and writes the file only below the project folder with no symbolic link or reparse point on the way (`confined_path`), writes through a temporary file and `os.replace`, keeps unreadable content as `session.json.corrupt-<time>`, never overwrites a newer schema and reports write failures. The state is data: it opens files in the editor and restores breakpoints and watches. It runs nothing on this computer; a saved breakpoint condition is a single-line GDB expression evaluated against the target while debugging, and breakpoints carry no GDB command lists. `forgem session` only reads. | Verified locally (`test_workspace.py`, `test_workspace_ui.py`); symbolic-link cases skip where links cannot be created |
| 18 | Board packages (`<config>/boards/*.json`) | A board package comes from whoever publishes it. It could try to name a script or file of its own for a tool to run, pass extra tool arguments, change a device ForgeM already knows, or be a link to another file. | Board packages are data (ADR 0010). OpenOCD scripts must be names from OpenOCD's own search path (`interface/…`, `target/…`, `board/…`); absolute paths and `..` are refused, a pyOCD target must be a plain name, and there is no field for extra tool arguments. A package cannot replace a built-in or CMSIS-pack device; duplicates keep the first file and are reported. `forgem boards --install` reads the file once (at most 1 MiB), refuses a package with errors and writes exactly the content it checked, atomically, below the configuration folder; symbolic links in that folder are ignored. Debugging a project made from a board still asks the workspace trust question (row 3). | Verified locally (`test_boards.py`); symbolic-link case skips where links cannot be created |
| 19 | Session records (`.forgem/sessions/`, ADR 0011) | A project can arrive with `.forgem/sessions/` already present: a folder swapped for a symbolic link while ForgeM writes could redirect a record outside the project; a record folder could hold files ForgeM never wrote, which a cleanup must not delete; a copied `local.json` could turn recording on; a different `.gitignore` could let records be committed. Records hold UART and semihosting output, Renode traces and peripheral logs, and GDB stop observations, all of which can contain secrets; saved GDB values can hold application data. | Every record operation is relative to an open directory descriptor, one component at a time with `O_NOFOLLOW`, so a link met on the way is refused, never followed, and a swapped folder cannot redirect a write or delete. Delete and retention remove only files a manifest names plus ForgeM's manifest, lock and temporary files, and never pinned, active, interrupted or damaged records. `local.json` is bound to the canonical project folder and a per-user id, so a copied file grants nothing. ForgeM creates `.forgem/sessions/.gitignore`, never replaces a different one (it records nothing instead) and never edits your own `.gitignore`. Manifests keep an allowlist of launch facts with paths masked, never raw command lines or environment variables. Recording is opt-in, and each sensitive capture (GDB values, trace, peripheral logs, semihosting) needs its own local grant; the GUI asks for a privacy acknowledgement before enabling one, and GDB values are kept only for the target's listed expressions, never the console or MI history. Recording is refused on network filesystems. On Windows it is disabled (fails closed) until the handle-relative design is verified natively. | Linux, real filesystem (`test_records.py`, `test_recording_config.py`, `test_real_records.py`, `test_assertions.py`, `test_records_view.py`), including a concurrent link-swap adversary; macOS: hosted job; Windows: recording refused, verified on the hosted Windows job |

## Workspace trust

Trust is per project file. ForgeM stores, in your own `settings.json`, a short digest of each
setting you accepted. A project stays trusted while every setting it has is one you
accepted. Removing a setting, or copying it to another target, keeps the trust. A new one
asks again, for example after `git pull`. Settings you change yourself in **Project
Options** of a trusted project stay trusted. An untrusted project is never trusted by
saving its options.

The optimization field is passed to the compiler as one argument, so it is checked for
the same execution options as the compiler flag lists. A separate `--ld-path` argument
includes its program path in the trust fingerprint; changing that path asks again.
Project checks use the same findings and print them before building.

This is a check of known execution options and file paths, not a sandbox or a hash of
the contents of accepted scripts. Editing a script at an accepted path does not ask
again. Review changes to trusted projects before executing them.

The command line asks nothing: typing `forgem build` names the project, which is consent, as
with `make`. It prints a `warning:` that lists the same settings when the project is not
trusted in the GUI.

Decision record: [0004 Workspace trust](../decisions/0004-workspace-trust.md).

## Not covered yet

* **EVT-01 event ingestion and import (Phase 04).** Threats include malformed or oversized
  imported traces, untrusted extension producers, index tampering and unbounded queues. The M4.1
  in-memory core now has fail-closed validation, immutable payload ownership and bounded queues.
  M4.2 local importers use finalized schema-1 manifests, confined regular-file handles,
  SHA-256 and size verification, bounded parsing, explicit format checks and cancellation.
  The same opened handles are used for verification and parsing; handle and
  confined-path identity, size, modification/change times and artifact metadata
  (including recording grants) are checked before and after parsing. A changed
  artifact fails the import. Already delivered items are not rolled back; consumers
  must inspect its terminal report. This detects ordinary concurrent modification,
  not every attack by a privileged or concurrently hostile filesystem.
  Raw artifacts are not modified, GDB values require recorded authorization, and
  Windows confinement refusal is unchanged. An incomplete import report is not a trusted
  complete stream. Event persistence and indexes do not exist yet. The remaining planned controls are in
  [Phase 04 specification §11](../development/phase-04-specification.md): confinement, bounded
  indexes, and derived indexes that never replace raw artifacts. A row will be added to the table
  above when those controls are implemented and tested.
* **SEC-02 remainder:** on systems that forbid unprivileged user namespaces (for example
  Ubuntu's AppArmor restriction), Renode still listens on all interfaces and ForgeM only warns.
  A bind-address option in Renode itself (to propose upstream) would close this everywhere.
  On Windows and macOS there are no Linux namespaces; `forgem/engines/isolate.py` imports there
  but refuses to enter a namespace, so it never pretends to isolate (FND-02).
* **SEC-03:** another program running as you that swaps folders while a pack installs or a
  Clean runs. ForgeM checks before each step but has no atomic, descriptor-based deletion yet.
* **ForgeM killed abruptly (ENG-01):** on Linux and macOS the engine's process-group leader is
  a small guardian (`forgem/engines/guardian.py`) that starts the engine and holds a pipe whose
  only writer is ForgeM. When the kernel closes that writer, the guardian sends SIGTERM to the
  group, waits a bounded three seconds, then sends SIGKILL. A separate status pipe reports the
  engine's exit code without ending supervision of its helpers. Windows is covered by the Job
  Object's kill-on-close. Linux `PR_SET_PDEATHSIG` is not used because it fires when the thread
  that started the process exits, and the IDE starts servers on a worker thread. Helpers that
  outlive the engine but precede ForgeM's disposal are supervised by the guardian until disposal
  or death. Tool version and feature probes run under the same guardian on POSIX, so a tool
  that hangs during a probe also ends when ForgeM is killed
  (`test_owner_death.py::test_killing_owner_during_a_version_probe_removes_the_probed_tool_tree`).
* Dependency and vulnerability scanning (`pip-audit`, OSV-Scanner) and an SBOM: REL-01 and LIC-01.
* Physical safety: flashing and erasing a board need explicit confirmation. Erasing the
  whole chip is a red, non-default button. Option bytes and read protection are not written
  by ForgeM.
