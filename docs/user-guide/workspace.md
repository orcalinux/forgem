# Workspace and panels

The editor stays central. Project is on the left; Watch/Call Stack/RTOS and
Registers/Peripherals/Memory are on the right. Build, Output, Debug Console,
Search and Logic Analyzer are dockable tools.

![Workspace](../assets/screenshots/workspace-dark.png#only-dark)
![Workspace](../assets/screenshots/workspace-light.png#only-light)

## Show, hide and recover

Drag dock headers to split, tabify or float. Every panel in **View** shows a
checkmark while open. A panel behind another dock tab remains open and checked.
Choosing it raises it; the status bar reports the resulting shown/hidden state.

**View → Reset Layout to Default** restores positions, sizes, visibility, dock
groups, active dock tabs and toolbar arrangement, then persists the result.
It keeps open files, unsaved changes, project configuration, breakpoints, watches
and appearance settings. This is not an application factory reset.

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
