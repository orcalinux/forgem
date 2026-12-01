# Customize ForgeM

**Objective:** make the IDE comfortable without changing projects or firmware behavior.

## Theme and interface size

Open **Tools → Preferences** (++ctrl+comma++) → **Appearance**. Choose Dark, Light or
System. Interface size scales text, icons, panels and dialogs together on the next launch.
It respects an explicit `QT_SCALE_FACTOR` if one is already set.

![Appearance settings](../assets/screenshots/appearance-dark.png#only-dark)
![Appearance settings](../assets/screenshots/appearance-light.png#only-light)

## Editor fonts

Choose an installed font in **Editor font**: type to filter the list, and a live preview
shows `0O 1lI -> !=` so you can tell similar characters apart. **Monospaced fonts only**
is on by default; turn it off to see every installed family. Nerd Fonts appear by
name. Set the default point size here. Tab width and the other typing options are on
the **Editor** page; see [Preferences](../user-guide/preferences.md).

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

Use **Tools → Keyboard Shortcuts** (++ctrl+alt+k++) to search and change bindings. A key
already in use is moved only after you confirm. See the
[shortcut guide](../user-guide/keyboard-shortcuts.md).
