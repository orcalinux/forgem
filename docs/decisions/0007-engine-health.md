# 0007 Asynchronous installed-tool health and version negotiation

**Status:** Accepted (Phase 02C milestone; ENG-01 remains IMPLEMENTING)

## Context

Before Phase 02C each surface asked the installed tools its own way:

* `tools.verify` ran `<tool> --version` with an unbounded `subprocess.run` (15 s timeout,
  no process-tree kill), and the Tool Manager constructor ran it for every tool **on the GUI
  thread** (about 0.5 s with nine local tools, unbounded with a hanging one).
* `ui/diagnostics.py` started its own `QProcess` per tool; `engines/qemu.py` and
  `engines/renode.py` each had their own version helpers; the CLI printed only paths.
* Versions were read with per-tool regular expressions. The GDB one took the *first* number,
  so an Arm GNU Toolchain GDB (`GNU gdb (Arm GNU Toolchain 14.2.Rel1) 16.3`) reported `14.2`.
* No result was cached, so every window probed again; nothing said whether a version had
  been exercised, and capability catalogs said only "executable found; installed-build features
  not negotiated".

## Decision

One Qt-free pipeline in `forgem.core`, consumed by the GUI, the CLI and the engine adapters:

1. **Discovery** (`core/toolchain.py`, filesystem only, about 2–6 ms locally). Order: the
   executable configured in Settings; the toolchain folder or ForgeM's managed tools folder;
   absolute `PATH` entries (relative and empty entries are never searched); well-known install
   folders. An invalid configured executable is reported as a problem and the tool stays
   *not found*; other installations are listed as alternatives and never chosen silently.
   The workspace is never searched.
2. **Probe** (`core/probe.py`). Argument arrays only, no shell, `stdin` closed, a neutral temporary
   working directory, fixed `C` locale, 64 KiB output cap (still drained), control characters
   stripped, a deadline and a cancel event. On POSIX the probe is a session leader. ForgeM
   kills the group before reaping that leader, even after a normal exit and even if a helper
   closed its output streams. On Windows the guarded launcher joins a kill-on-close Job Object
   before starting the tool. ForgeM refuses to probe if it cannot establish ownership.
   The output reader owns the pipe, so cleanup never blocks
   closing it from another thread.
3. **Version parsing** (`core/versions.py`). Tool-specific extraction keeps the raw banner,
   parsed release, vendor/distribution and build text. Pre-releases and development builds are
   flagged; comparison is numeric, never by string; ambiguous text yields no version.
4. **Feature negotiation** where the tool documents runtime discovery: GDB `-list-features`
   (MI) plus `set architecture armv7`, and QEMU `-machine help`. A GDB that cannot select an
   Arm architecture is `INCOMPATIBLE`; a missing MI feature restricts only the capability that
   needs it; a QEMU without some mapped boards restricts those boards; with none, `INCOMPATIBLE`.
   A failed feature probe is a diagnostic, never a verdict.
5. **Compatibility policy** (`CompatPolicy`). `TESTED` only for the releases ForgeM's real-engine
   tests ran against, and only on Linux: arm-gcc 14.2.1, binutils 2.44, GDB 16.3, Renode
   1.17.1, QEMU 9.2.4. Everything else is `UNKNOWN` ("untested; nothing is blocked").
   The production policy has **no** minimum or maximum version rules: none has been
   established from upstream documentation or a reproduced failure. `VersionRule` exists for
   when one is.
6. **`HealthService`** (`core/health.py`). A pool of three daemon workers; equivalent concurrent
   requests share one probe; a request for another executable of the same tool supersedes
   (cancels) the older one and its late answer is discarded by generation; the last subscriber's
   release cancels a probe; `shutdown()` cancels everything. Results are immutable `ToolHealth`
   records with state, version, compatibility, restrictions, features, probe argv, outcome, exit
   status, duration, timestamp and diagnostics.
7. **Capability integration** (`engines/health_facts.py`). Health feeds only the
   *environment* fact. `AVAILABLE`/`LIMITED` are supported and disclose version, compatibility,
   negotiation and "not verification evidence"; `MISSING`, `INCOMPATIBLE`, `UNRESPONSIVE` and
   `PROBE_FAILED` are unavailable; `STALE` is temporary; `NOT_CHECKED`, `CHECKING` and `UNKNOWN`
   fail closed as unknown. Inside a debug session only an `INCOMPATIBLE` GDB overrides the live
   MI connection; `DebugSession.start` refuses a cached incompatible GDB before starting anything.
   Catalogs never probe: they read the context or the cache.
8. **Qt** (`ui/health_model.py`). `HealthModel` requests without blocking and receives results
   through a queued signal; a lock makes `close()` final, and a request generation rejects
   queued answers for superseded requests even when the executable path is unchanged.
   Closing releases its probes. The main window and Tool Diagnostics use this model.
   Tool Manager runs discovery and checks in its existing worker. `run_gui` shuts down
   the health service after the event loop.
9. **CLI.** `forgem toolchain [--json] [--check] [--refresh] [--redact]` and
   `forgem engines [--refresh]` call the same service. `--check` exits 3 when a required tool
   (arm-gcc, arm-binutils, gdb) is missing and 4 when one is incompatible, unresponsive, failed
   its probe or is unknown; otherwise 0.

### Cache identity and freshness

Key: tool id, executable path, whether negotiation applies (tools without a negotiator share
one answer), missing companion tools, and a hash of `PATH`, `PATHEXT`, `LD_LIBRARY_PATH`,
`DYLD_LIBRARY_PATH` and `DYLD_FALLBACK_LIBRARY_PATH` (never logged). A cached answer is reused
only while the executable's real path, size and modification time are unchanged. A usable answer
is fresh for 300 s, a failure for 15 s; `lookup()` returns an answer older than 3600 s as `STALE`.
At most 64 answers are kept (oldest evicted). `--refresh`, "Detect Again" and `force=True`
bypass the cache. No cross-launch cache: discovery is milliseconds and a full check of nine local
tools about 0.3 s, so persistence would add invalidation risk without benefit.

### Layering exception

`core/probe.py` lazily imports the existing Qt-free process primitives. It uses
`engines/windows_job.Job` on Windows and `engines/session.LeaderWatch` on POSIX.
`tests/test_architecture.py` allows those two dependencies. A future shared ownership
module can give both the session and probe layers the same lower-level imports.

## Official sources (accessed 9 December 2026)

| Behaviour relied on | Source | Decision |
|---|---|---|
| GDB `-list-features` returns feature names (`pending-breakpoints`, `data-read-memory-bytes`…) | [GDB/MI Support Commands](https://www.sourceware.org/gdb/current/onlinedocs/gdb.html/GDB_002fMI-Support-Commands.html) | Negotiate MI features at run time instead of by version |
| GDB `set architecture` / `show architecture` | [GDB manual, Targets](https://sourceware.org/gdb/current/onlinedocs/gdb.html/Targets.html) | Non-Arm GDB is `INCOMPATIBLE` |
| QEMU `-machine help` lists machines; `-version` | [QEMU invocation](https://www.qemu.org/docs/master/system/qemu-manpage.html) | Restrict mapped boards to those offered |
| OpenOCD `--version` / `-v` | [OpenOCD Running](https://openocd.org/doc/html/Running.html) | Version probe only |
| GCC/binutils `--version` | [GCC Overall Options](https://gcc.gnu.org/onlinedocs/gcc/Overall-Options.html) | Version probe only |
| pyOCD `--version` | Not found in [pyOCD command reference](https://pyocd.io/docs/command_reference.html) | Locally observed only (0.13.1 prints the bare version) |
| Renode `--version` | Not found in [Renode documentation](https://renode.readthedocs.io/en/latest/introduction/using.html) | Locally observed only (`Renode v1.17.1…`) |

No upstream page documents a minimum version for ForgeM's use, so none is enforced.

## Consequences

* The GUI never runs a version or feature probe on its thread; the Tool Manager opens in
  about 72 ms instead of about 0.5 s locally (`.forgem/development/evidence/phase02c/performance.json`).
* Health is installation evidence only: it never proves that a board, a probe or a firmware
  workflow works, and it is kept apart from target, session and verification facts.
* `core/toolchain.detect()` resolves paths synchronously in the main-window setup and
  action handlers that need paths immediately, and as a fallback when About has no
  main-window toolchain. Discovery opens no subprocess, but slow or remote filesystems
  can still delay those callers. Tool Manager's initial discovery and refresh run in a
  worker. `providers.installed_version()` is a synchronous adapter API with no GUI
  callers. The GUI reads cached health and receives probe results asynchronously.
* Not in this decision: external GDB attach, live-sampler shutdown, abrupt-owner-death
  supervision and Windows-native lifecycle fixtures (all still open under ENG-01).
