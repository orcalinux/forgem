---
description: Install ForgeM, choose a toolchain and build a real Cortex-M project.
---
# Get started

ForgeM is an independent, MIT-licensed embedded systems engineering platform.
For Arm Cortex-M firmware it brings editing, GCC builds, GDB debugging, simulation
and engineering views into one workspace. You can begin with a simulator; a physical
board is optional.

<div class="grid cards" markdown>

- :material-download: **Install**

    Prepare the application and its offline Help Center.

    [Installation options](install.md)

- :material-tools: **Set up your tools**

    Discover GCC and GDB, then choose a hardware server or simulator.

    [Toolchain setup](toolchains.md)

- :material-file-code-outline: **Create a project**

    Generate a supported template and build it.

    [Your first project](first-project.md)

- :material-debug-step-over: **Explore a running program**

    Set a breakpoint, inspect variables and collect software samples.

    [First debug session](../tutorials/first-debug-session.md)

</div>

!!! info "What has been verified?"
    The [capability reference](../reference/capabilities.md) separates implemented
    behavior, simulator evidence and hardware-dependent capabilities. Support for
    a CPU or device pack does not guarantee that every peripheral or probe is supported.

![ForgeM workspace](../assets/screenshots/workspace-dark.png#only-dark)
![ForgeM workspace](../assets/screenshots/workspace-light.png#only-light)
