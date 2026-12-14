# 0010 Per-device support levels and data-only board packages

**Status:** Accepted (DEV-01; verified on hosted run `48904745194` at `60b3d1f`)

## Context

The device database (`forgem.core.devices`) already had two layers: the built-in seed parts
and devices written by the CMSIS-Pack installer. It said nothing about what ForgeM can do
with a part. New Project offered every device the same way, although RP2040 and LPC1768
cannot be simulated by any board ForgeM maps, generic CMSIS cores only run on QEMU's core
model, and debug settings are only recorded (never verified on hardware). A board (a part
wired to a probe) had no representation: every new project started with ST-Link and
`target/stm32f1x.cfg` unless the part recorded something better.

The task's two acceptance criteria are "known/build/debug/simulation support distinguished
per MCU" and "custom board packages". The directive section it points to (§11) is
unavailable; the scope below follows the criteria and the existing code.

## Decision

1. **Support is computed, not declared per part.** `forgem.engines.device_support`
   derives four aspects for any `Device`, each a level plus a capability `Fact` (state and
   reason, ADR 0006):
   * `known`: `built-in`, `cmsis-pack` or `board-package` (where the memory map came from);
   * `build`: `generated` when the core has a GCC `-mcpu` ForgeM writes startup code and a
     linker script for, else `unsupported`;
   * `debug`: `configured` when an OpenOCD target script or pyOCD target is recorded, else
     `unknown`. The reason always says it needs a probe and the board and is not verified
     on hardware;
   * `simulation`: `peripherals` when a Renode platform models the part (the simulator's
     existing prefix table), `core-only` when a mapped QEMU board has the core, the FPU and
     a memory map that holds the part's RAM and flash start, else `none`.
   It reads no file and starts no tool, so the GUI can call it while a dialog is open.
   Like every snapshot it is evidence-free: installed-tool health stays with ADR 0007 and
   end-to-end verification with the evidence records.
2. **Board packages are data.** A package is a JSON file (`schema: 1`) in
   `<config>/boards/` with `boards` and optional custom `devices`. A board names a device,
   a probe tool (`openocd`, `pyocd`, `simulator`), OpenOCD scripts from OpenOCD's own
   search path (`interface/…`, `target/…`, `board/…`, no absolute path, no `..`), a pyOCD
   target token, a probe clock and a simulated board ForgeM already knows. There is no
   field for extra tool arguments, so installing a package cannot make a tool run a file
   the package supplies. Unknown fields are warnings and are ignored.
3. **No silent changes to known parts.** Custom devices are validated (part-number name,
   Cortex-M core GCC builds for, FPU, interrupt count, clock, 32-bit memory regions,
   linker region identifiers and access flags, and the same debug-script rules as boards).
   They join the database after
   the built-in and pack layers; they never replace a known device. Duplicate boards and
   devices keep the first package by file name. Every dropped entry is a diagnostic.
4. **Install checks first.** `install_package` (`forgem boards --install FILE`) reads the
   file once (at most 1 MiB), refuses a package with errors, checks it against the
   installed ones and writes the content it checked with the atomic, confined writer of
   ADR 0009, so a file changed after the check is not what gets installed. Symbolic links
   in the boards folder are ignored.
5. **Boards apply to projects through one function.** `apply_board` sets the debug
   settings of a target; `create_project(..., board=...)` refuses a board for another
   device. New Project shows a Board row when packages are installed, fills the device,
   probe and interface from it and keeps the user's later probe choices; it shows the four
   support lines for the selected device. `forgem new --board NAME` does the same.
6. **Command line.** `forgem devices` prints each part's support summary and `--json`
   adds `source` and `support` (additive keys). `forgem boards [--json]` lists packages,
   boards with their device support, custom devices and diagnostics; exit 0, 1 when a
   package has errors, 2 when an install is refused.

## Consequences

* ForgeM ships no board package of its own: inventing boards without hardware evidence
  would be exactly the unverified claim this record avoids.
* Adding a Renode platform or QEMU machine to the simulator tables changes the computed
  simulation level of every matching part without editing device data.
* DEV-01 originally loaded the device and board files on the GUI thread. Phase 03 M3.2
  loads the catalog on a worker and uses the selected snapshot when creating the project.

## How it is checked

`tests/test_boards.py` (validation and refused scripts, unknown fields, custom devices,
no override of known parts, duplicates, symbolic links, atomic and refused installs, a
source file swapped after the check,
`apply_board`, `forgem new --board`, `forgem boards` and `forgem devices` output and exit
codes, and the New Project dialog) and `tests/test_device_support.py` (all four aspects
for every built-in part, the simulation matching rules, and that the computation reads no
file and the board module stays Qt- and engine-free).
