# Keyboard shortcuts

Every command in ForgeM can be found and rebound in **Tools → Preferences → Keyboard
Shortcuts**. To open that page directly, use **Help → Keyboard Shortcuts** or
**Tools → Keyboard Shortcuts** (++ctrl+alt+k++).

![The keymap filtered to breakpoint commands](../assets/screenshots/prefs-keymap-dark.png#only-dark)
![The keymap filtered to breakpoint commands](../assets/screenshots/prefs-keymap-light.png#only-light)

## Find a command

Type a command name (`breakpoint`) or a key (`ctrl+shift+f`) in the search field. Commands
are grouped by menu, and the count on the right says how many match.

## Change a shortcut

1. Select the command.
2. Click the shortcut field and press the new keys.
3. Click **Assign**.

If another command already uses those keys, ForgeM names it and asks before **moving** the
shortcut. The other command is left without one, so two commands never share a key.

- **Remove** leaves the selected command without a shortcut.
- **Reset** gives the selected command its default back. If the default key was given to
  another command in the meantime, that command loses it.
- **Reset All Shortcuts** puts every command back to its default.

Changed shortcuts are shown in the accent colour. Like every preference, they take effect
with **Apply** or **OK**, and **Cancel** discards them. Shortcuts from your desktop or
window manager can still take priority over ForgeM's.

## Share a keymap

**Export…** writes your changes, and only your changes, to a JSON file:

```json title="forgem-keymap.json"
{
  "forgem-keymap": 1,
  "shortcuts": {
    "debug.enable_bp": "Ctrl+Shift+F9",
    "edit.goto": "Ctrl+L"
  }
}
```

**Import…** loads such a file into the editor so you can review it before applying.
Commands this version does not have are skipped and listed. A file in which two commands
would share a key is refused as a whole, so nothing is changed.

## Default shortcuts

| Action | Default |
|---|---|
| Command Palette | ++ctrl+shift+p++ |
| Help | ++f1++ |
| New / Open | ++ctrl+n++ / ++ctrl+o++ |
| Save / Save All | ++ctrl+s++ / ++ctrl+shift+s++ |
| Close / Close All | ++ctrl+w++ / ++ctrl+shift+w++ |
| Next / Previous tab | ++ctrl+tab++ / ++ctrl+shift+tab++ |
| Find / Replace | ++ctrl+f++ / ++ctrl+h++ |
| Find Next / Previous | ++f3++ / ++shift+f3++ |
| Find / Replace in Files | ++ctrl+shift+f++ / ++ctrl+shift+h++ |
| Go to Line / Definition | ++ctrl+g++ / ++f12++ |
| Back / Forward | ++alt+left++ / ++alt+right++ |
| Suggestions / Comment | ++ctrl+space++ / ++ctrl+slash++ |
| Fold / Unfold | ++ctrl+alt+bracket-left++ / ++ctrl+alt+bracket-right++ |
| Fold All / Unfold All | ++ctrl+k++ ++ctrl+0++ / ++ctrl+k++ ++ctrl+j++ |
| Add Cursor Above / Below | ++alt+shift+up++ / ++alt+shift+down++ |
| Add Next Occurrence | ++alt+j++ |
| Select All Occurrences | ++ctrl+alt+shift+j++ |
| Add or remove a caret | ++alt++ + click |
| Editor zoom in / out / reset | ++ctrl+plus++ / ++ctrl+minus++ / ++ctrl+0++ |
| Build / Rebuild | ++f7++ / ++ctrl+alt+f7++ |
| Program board | ++f8++ |
| Start / stop debug | ++ctrl+f5++ |
| Start simulator | ++ctrl+shift+f5++ |
| Run / Halt | ++f5++ / ++shift+f5++ |
| Step Over / Into / Out | ++f10++ / ++f11++ / ++shift+f11++ |
| Step Into / Over Instruction | none by default (Debug menu, Disassembly panel) |
| Toggle breakpoint | ++f9++ |
| Enable/disable breakpoint at cursor | ++ctrl+f9++ |
| Run to Cursor (halted target) | ++ctrl+f10++ |
| Logic Analyzer | ++ctrl+shift+l++ |
| Firmware analysis | ++ctrl+alt+m++ |
| Switch theme | ++ctrl+alt+t++ |
| Preferences | ++ctrl+comma++ |
| Keyboard shortcuts | ++ctrl+alt+k++ |

Ctrl+Equals and Ctrl+mouse wheel also zoom the editor. Ordinary wheel scrolling is
unchanged. See [line editing](editor.md) and the generated
[complete command reference](../reference/commands.md).
