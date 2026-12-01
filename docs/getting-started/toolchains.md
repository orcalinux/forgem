# Set up toolchains

**Objective:** compile a template and connect a supported debugger without
entering tool paths that ForgeM can discover itself.

## Build tools

Install Arm GNU GCC, including `arm-none-eabi-gcc`, `objcopy` and `size`.
On Debian:

```sh
sudo apt install gcc-arm-none-eabi binutils-arm-none-eabi \
    libnewlib-arm-none-eabi gdb-multiarch openocd
```

Or let ForgeM do it: **Tools → Tool Manager → Install Required** shows exactly which
packages it will install, then installs them through `apt` with your desktop's password
prompt. On other platforms, use the tool vendors' supported installers. Restart ForgeM
after changing `PATH`.

1. Open **Tools → Tool Manager**. Every tool ForgeM uses is listed with its status, version
   and location. ForgeM runs each one to check that it works.
2. Install anything marked **Required** that is missing, or press **Detect Again** after
   installing it yourself.
3. Only if detection chose the wrong copy, set a path in **Tools → Preferences →
   Toolchains** or with **Set Custom Path…** in the tool's **⋯** menu.
4. Build the [first project](first-project.md).

![Tool Manager](../assets/screenshots/tools-dark.png#only-dark)
![Tool Manager](../assets/screenshots/tools-light.png#only-light)

See [Tool Manager and simulators](../user-guide/tools.md) for install ownership, repair
and removal.

## Choose a debug backend

| Backend | Required software | Connection |
|---|---|---|
| OpenOCD | Arm-capable GDB and OpenOCD | Compatible probe, board and interface/target scripts |
| pyOCD | Arm-capable GDB and pyOCD | Compatible probe, target and device support |
| Simulator | Arm-capable GDB and Renode or QEMU | A machine model compatible with the project |

**Tools → Simulator Manager** installs Renode and QEMU into ForgeM's own folder
(Linux x86-64, no password needed). Installing a simulator downloads it; Help itself
needs no network.

!!! warning "Tool availability is not target compatibility"
    A detected executable does not prove a probe can program your board. Check
    [targets and limitations](../reference/targets.md). Board power, USB permissions,
    transport settings and target scripts still matter.

The [troubleshooting table](../troubleshooting/index.md) covers missing compilers,
OpenOCD errors and debug-symbol problems.
