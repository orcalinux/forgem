# ENG-01 abrupt owner-death supervision

10 December 2026. This milestone closes the Linux/macOS orphan window where a
simulator or GDB server and its helpers outlived a ForgeM process that was
killed (SIGKILL, crash, interrupted test run). It is based on `a12e538` and is
staged separately from the non-blocking sampler stop milestone.

## Design

On POSIX the group leader is now `forgem/engines/guardian.py`, a stdlib-only
script run with `python -I`. The guardian leads its own process group, starts
the engine with a detached stdin, and holds a pipe whose only writer is ForgeM.
When the kernel closes that writer (ForgeM died), the guardian sends SIGTERM to
the group, waits a bounded 3 s, then sends SIGKILL. A separate status pipe
reports the engine exit code, so `SimulationSession` can mark FAILED with the
real exit code while the guardian stays alive to supervise helpers that outlive
the engine. Windows keeps the kill-on-close Job Object path.

## Before

`before-head.txt` runs the new `test_owner_death.py` against HEAD: both cases
fail because the SIGTERM-ignoring helper survives the owner's death.
The local account name in pytest temporary paths is redacted as `<user>`, as in
earlier evidence.

## After

- `owner-death.txt`: both owner-death cases pass (engine running, and engine
  already exited with its SIGTERM-ignoring helper still alive). The helper,
  engine and guardian die and the loopback port can be rebound; an unrelated
  bystander survives.
- `focused-run.txt`: 210 passed, one native Windows skip, across engine,
  foundation-safety, debugger lifecycle, probe, UI and capability suites.
- `real-engine.txt`: the real Renode and QEMU firmware-debug workflows and the
  real GDB breakpoint test pass with the guarded launcher (16 passed).
- `final-full-run.txt`: the full suite on a scratch export of `a12e538` plus
  both the sampler-stop and owner-death changes (the combined tree that is
  committed): 1301 collected, 1300 passed, 0 failed, 1 skipped (native Windows
  Job Object case). Strict docs, UI contracts, Help verification (404 checks,
  0 failures), registry check and `git diff --check` also passed on that tree.

Environment: Debian 13 x86-64, Python 3.13.5, Qt 6.12.0, Renode 1.17.1,
xPack QEMU 9.2.4, Arm GCC 14.2.1, GDB 16.3. Hosted verification is recorded
after the implementation commit.

## Residual window

- Helpers left after the engine exits but before ForgeM disposes the session
  are still covered only after ForgeM disposes or dies; the guardian remains
  the supervisor for that interval.
- The health probe uses the guarded launcher on Windows and `LeaderWatch` on
  POSIX, and is not guardian-wrapped on POSIX. That probe path is separately
  owned and remains a documented limitation.

`manifest.json` fingerprints the sources, tests and logs above.
