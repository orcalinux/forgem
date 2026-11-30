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

On other platforms, use the tool vendors' supported installers. Restart ForgeM
after changing `PATH`.

1. Open **Tools → Settings → Toolchain**.
2. Choose **Detect tools now**. Check the detected paths.
3. Override the toolchain directory or prefix only if discovery chose the wrong tools.
4. Open **Tools → Toolchain Status** to inspect availability.
5. Build the [first project](first-project.md).

![Toolchain settings](../assets/screenshots/settings-dark.png#only-dark)
![Toolchain settings](../assets/screenshots/settings-light.png#only-light)

## Choose a debug backend

| Backend | Required software | Connection |
|---|---|---|
| OpenOCD | Arm-capable GDB and OpenOCD | Compatible probe, board and interface/target scripts |
| pyOCD | Arm-capable GDB and pyOCD | Compatible probe, target and device support |
| Simulator | Arm-capable GDB and Renode or QEMU | A machine model compatible with the project |

**Tools → Install Simulators** manages supported simulator installations. Installing
a simulator may download additional software; essential Help itself needs no network.

!!! warning "Tool availability is not target compatibility"
    A detected executable does not prove a probe can program your board. Check
    [targets and limitations](../reference/targets.md). Board power, USB permissions,
    transport settings and target scripts still matter.

The [troubleshooting table](../troubleshooting/index.md) covers missing compilers,
OpenOCD errors and debug-symbol problems.
