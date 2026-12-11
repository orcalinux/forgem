# Workspace and panels

The editor stays central. Project is on the left; Watch/Call Stack/RTOS and
Registers/Peripherals/Memory are on the right. Build, Output, Debug Console,
Search and Logic Analyzer are dockable tools.

![Workspace](../assets/screenshots/workspace-dark.png#only-dark)
![Workspace](../assets/screenshots/workspace-light.png#only-light)

## Start page

With no project open, ForgeM shows the start page. Its workflows are grouped:

| Group | Workflows |
|---|---|
| Get started | New project, Open project, FreeRTOS example, Import Keil project |
| Verify and analyse | Check projects, Device packs |
| Environment | Tool Manager, Documentation |

Each card checks the tools ForgeM found on this computer:

- A muted note names a tool a **later step** needs. For example, *Building needs Arm GCC*
  on New project: you can still create the project, but building it needs GCC.
- A warning-colored **Needs …** note and a dashed border mean the workflow **cannot run**
  without that tool. Check projects needs Arm GCC. Clicking a blocked card opens the
  Tool Manager instead.

The pills in the banner (GCC, GDB, Probe, Simulator) show what was found. The
Simulator pill's tooltip names the engines found (Renode, QEMU). Click a pill for
details, or to install a missing simulator. The recent-projects list on the right can
be filtered by name, chip or folder.

## Show, hide and recover

Drag dock headers to split, tabify or float. Every panel in **View** shows a
checkmark while open. A panel behind another dock tab remains open and checked.
Choosing it raises it; the status bar reports the resulting shown/hidden state.

**View → Reset Layout to Default** restores positions, sizes, visibility, dock
groups, active dock tabs and toolbar arrangement, then persists the result.
It keeps open files, unsaved changes, project configuration, breakpoints, watches
and appearance settings. This is not an application factory reset.

## Saved workspace state

When you close a project, ForgeM saves its open files, breakpoints, watches, the
Memory address and the Logic Analyzer setup in `.forgem/session.json` next to the project
file, and restores them when the project opens again. The window layout and recent
projects are part of your settings instead, because they belong to this computer.

- A state file from an earlier ForgeM opens normally and is saved in the current format.
- If the file cannot be read, ForgeM keeps it as `session.json.corrupt-<time>`, says so in
  **Output** and starts with an empty state. A state file from a newer ForgeM is left
  unchanged, and that session is not saved.
- Files that were open, or that have saved breakpoints, but no longer exist are listed in
  **Output**.
- If the state cannot be saved, **Output** and the status bar say why.
- ForgeM writes the file only inside the project folder and never through a symbolic link.

`forgem session PROJECT` shows the same state from the command line, together with the
target's firmware files and SVD file and anything that is missing.

## Files and project groups

With a project open, **File → New File** asks for a name, group and directory,
creates the file, adds it to the project and opens it. Choosing an existing name
adds that file without overwriting it. Right-click a group for **New File…** or
**Add Existing Files…**. Without a project, New File asks for a save location.

Built-in file icons distinguish source, headers, assembly, linker scripts, firmware
and documents. [File-type rules](../reference/file-types.md) explain classification.

Tabs can be reordered. The modified dot becomes an independent close control on
hover. Middle elision preserves extensions; the full path is in the tooltip. The
open-file list handles overflow. Tab context actions protect unsaved changes.

!!! warning "Closing modified files"
    Save must succeed before a tab closes. Cancel and Escape keep the editor open.
    **Don't Save** discards only after an explicit choice. Cancelling a multi-file
    close does not authorize discarding files on a later close.

## Discover commands and Help

++ctrl+shift+p++ searches real commands and their prerequisites.
++ctrl+alt+k++ opens searchable keyboard customization. ++f1++ opens Help.
Use documentation search for all articles; Find on Page only searches the current
article. Documentation is bundled locally and works offline after installation.
