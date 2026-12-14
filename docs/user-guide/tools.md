# Tool Manager and Simulator Manager

ForgeM drives external programs: the Arm GCC toolchain, GDB, probe servers and simulators.
**Tools → Tool Manager** shows each one, whether it works, where it is, who installed it,
and the one action that makes sense right now.

![Tool Manager with the compiler, debugger and probe tools](../assets/screenshots/tools-dark.png#only-dark)
![Tool Manager with the compiler, debugger and probe tools](../assets/screenshots/tools-light.png#only-light)

## What "Installed" means

ForgeM does more than look for a file. It **runs each tool once**, in the background, and
reads its version. For GDB and QEMU it also asks the installed build what it supports: a GDB
that cannot debug Arm is **Incompatible**, and a QEMU build without one of ForgeM's boards
does not offer that board. The window opens at once and rows show **Detecting…** until their
tool answers; a tool that does not answer within 8 seconds is stopped and marked
**Repair required**. Answers are reused for five minutes; **Detect Again** asks again.

| Status | Meaning |
|---|---|
| Installed | Found, runs, version read |
| Not installed | Not found in PATH, the usual folders or your chosen path |
| Repair required | Found, but it does not run or does not answer (broken link, wrong architecture, missing library, hangs) |
| Incompatible | Runs, but ForgeM cannot use this build (for example a GDB without Arm support) |
| Update available | A copy ForgeM installed is older than the version ForgeM offers |
| Downloading, Verifying, Installing… | An installation is running; the progress bar shows real progress |
| Failed / Cancelled | The last attempt did not finish; the reason is shown on the row |

Each tool is also marked **Required**, **Recommended** or **Optional**:

- **Required:** Arm GNU Toolchain, Arm binutils and GDB. These cover the default build and debug workflow.
- **Recommended:** OpenOCD, so you can program and debug real boards.
- **Optional:** C++ support, pyOCD, Renode, QEMU and GNU Make.

## Who owns a tool

The line under each description says who installed the tool:

- **System package**: installed by your distribution's package manager. ForgeM never removes it.
- **Installed by ForgeM**: downloaded into ForgeM's own folder (`~/.config/forgem/tools`).
  Only these copies can be removed from the Tool Manager.
- **Custom path (Preferences)**: the executable you chose in Preferences.
- **User installation**: a copy you installed yourself (for example in `/opt` or an xPack folder).

## Install what is missing

- **Install** on a row installs that tool.
- The header button installs a group of missing tools in one go. It reads **Install
  Required (n)** while a required tool is missing. Once those are in place it becomes
  **Install Recommended (n)**, and in the Simulator Manager **Install All (n)**. When
  everything is installed the button disappears. The **⋯** menu next to it can install
  required and recommended tools together.

Before anything happens, ForgeM shows a plan. It lists the packages, how each one is
installed, where it goes, the approximate download size, and whether an administrator
password is needed. Nothing is installed until you confirm.

!!! info "How ForgeM installs tools"
    - **System packages** use `pkexec apt-get install` with your distribution's own
      repositories. Your desktop asks for the password; ForgeM never sees or stores it.
    - **ForgeM-managed downloads** (Renode, QEMU) need no password. They come over HTTPS
      from the publisher, are checked against the publisher's SHA-256 checksum where one
      is published, and are unpacked safely: an archive cannot write outside its folder.
      A failed or cancelled install leaves nothing behind.
    - ForgeM never adds a package repository and never runs a downloaded script as root.

When no install method fits your system (for example no `apt` or an unsupported CPU), the
row says so and offers **Browse…** so you can point ForgeM at a copy you installed yourself.

## Row actions

The button on each row changes with the tool's state: **Install**, **Verify**, **Update**,
**Repair**, **Browse…**, or **Cancel** while the tool is busy. An installed tool never shows
a plain Install. The **⋯** menu holds the other actions:

- **Reinstall…**: reinstall a working copy on purpose.
- **Set Custom Path…** (or **Set Toolchain Folder…** for the compiler) and **Use Automatic
  Detection**: set or clear your own location. This is the same setting as in
  Preferences → Toolchains.
- **Open Installation Folder** and **Copy Path**.
- **Installation Details**: path, how it was found, other installations, version, compatibility
  (**tested** by ForgeM or **untested**, never blocked for that alone), restrictions, owner, install method and the output of the
  last check.
- **Remove…**: only for copies ForgeM installed.

## Simulators

**Tools → Simulator Manager** shows Renode and QEMU in the same layout.

![Simulator Manager with Renode and QEMU](../assets/screenshots/simulators-dark.png#only-dark)
![Simulator Manager with Renode and QEMU](../assets/screenshots/simulators-light.png#only-light)

| Simulator | What it models |
|---|---|
| Renode | Whole chips with peripherals: STM32F103, STM32F4, nRF52840. GPIO, UART, timers and interrupts behave like the real part. |
| QEMU for Arm | The Cortex-M core, NVIC and SysTick on generic boards (netduino2, mps2-an385/386/500…). Vendor peripherals such as GPIO or UART registers are **not** modelled. |

A device that Renode does not model falls back to QEMU, so only core code runs. On Linux
x86-64 both are installed into ForgeM's own folder without a password. The command line can
do the same: `forgem tools install renode qemu`. [Renode](renode.md) describes how ForgeM
checks, runs and cleans up after Renode.

### Which simulator runs your firmware

ForgeM picks the simulator when a debug session or check starts:

1. If the project names a board, that simulator is used. Boards starting with `renode:`
   belong to Renode; other names (such as `netduino2`) are QEMU machines.
2. Otherwise Renode is used when it is installed and models your chip.
3. Otherwise QEMU is used when the firmware fits one of its boards.

When none can run it, the message lists each simulator's reason (for example "Renode has no
model for LPC1768"). From the command line you can force one, and list what each offers:

```sh
forgem simulate ./uart/uart.forgem --engine qemu
forgem engines
```

`forgem engines` prints each simulator's path, checked version and compatibility, what ForgeM uses it for (serial
output, live memory, chip peripherals and so on) and the boards it offers. When a session
ends, ForgeM stops the simulator and any helper it started, and deletes the scripts it
generated for Renode.

## Tools ForgeM does not use

CMake, Ninja and clangd are listed as **not integrated**, not as missing. ForgeM builds with
its own compile scheduler and uses its own code indexer. GNU Make is detected for your own
scripts only.

## Troubleshooting

- **A tool shows Repair required.** Open **Installation Details** to see the error from
  running it. A system package can be repaired from the row. For a custom or hand-installed
  copy, choose a working executable with **Browse…**.
- **I installed a tool outside ForgeM.** Click **Detect Again**. Tools already on PATH are
  picked up automatically.
- **Installation asks for a password and fails.** You need `pkexec` (polkit) and an account
  that may install packages. The plan shows the exact `apt-get` command, so you can run it
  in a terminal instead.
