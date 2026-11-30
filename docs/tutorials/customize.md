# Customize ForgeM

**Objective:** make the IDE comfortable without changing projects or firmware behavior.

## Theme and interface size

Open **Tools → Settings → Appearance**. Choose Dark, Light or Match the system.
Interface size scales text, icons, panels and dialogs together on the next launch.
It respects an explicit `QT_SCALE_FACTOR` if one is already set.

![Appearance settings](../assets/screenshots/appearance-dark.png#only-dark)
![Appearance settings](../assets/screenshots/appearance-light.png#only-light)

## Editor fonts

Choose an installed fixed-pitch font in **Editor font** or enter a family name.
Installed Nerd Font families appear when Qt reports them as fixed-pitch. ForgeM
bundles JetBrains Mono; it does not require you to install an icon font.
Set the default point size and tab width here.

## Editor zoom

| Gesture | Result |
|---|---|
| ++ctrl+plus++ or ++ctrl+equal++ | Increase source font size |
| ++ctrl+minus++ | Decrease source font size |
| ++ctrl+0++ | Restore configured default |
| Ctrl + mouse wheel | Zoom only the editor |

Zoom applies across open and new files and persists. It does not edit text, clear
undo, move breakpoints or scale the rest of the IDE. Ordinary wheel scrolling is unchanged.
Help Center zoom is separate and affects only documentation.

## Arrange the workspace

Drag dock headers to split, tabify or float panels. View menu checks show which
panels are open. A panel behind another dock tab is still open.
**View → Reset Layout to Default** restores the canonical arrangement and saves
it, keeping open and unsaved files, project settings, watches and breakpoints.

Use **Tools → Keyboard Shortcuts** to search and change bindings. Registered
conflicts are refused. See the [shortcut guide](../user-guide/keyboard-shortcuts.md).
