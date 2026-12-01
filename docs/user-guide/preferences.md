# Preferences

**Tools → Preferences** (++ctrl+comma++) holds every setting ForgeM has, grouped into
categories. Each setting has a short description under it. Each one changes real behaviour:
there are no placeholder options.

![Preferences on the Editor page](../assets/screenshots/prefs-editor-dark.png#only-dark)
![Preferences on the Editor page](../assets/screenshots/prefs-editor-light.png#only-light)

## Find a setting

Type in **Search preferences** at the top left. The search looks at names, descriptions and
common alternative words, so `crlf`, `autocomplete`, `caret` or `nerd` find the right row.
Categories with no match are greyed out, and the count under the field says how many
settings match. On the Keyboard Shortcuts page the same text also filters the command list.

## Categories

| Category | What it controls |
|---|---|
| General | Reopen the last project at startup |
| Appearance | Theme, interface size, editor font, font size, editor zoom |
| Editor | Indentation, display (wrapping, whitespace, current line, indentation guides, matching brackets, cursor width), code assistance, saving |
| Keyboard Shortcuts | Every command and its key; see [Keyboard shortcuts](keyboard-shortcuts.md) |
| Build | Save before building, number of parallel compile jobs |
| Toolchains | Compiler folder and prefix, GDB, OpenOCD and pyOCD paths, plus a summary from the [Tool Manager](tools.md) |
| Debugger | Show variable values on hover while the target is halted |
| Simulation | Renode and QEMU paths, plus a link to the Simulator Manager |
| Devices and Packs | The CMSIS-Pack index the Pack Manager reads |

Leave a tool path empty to let ForgeM find the tool by itself. This is the usual choice.

## Apply, OK and Cancel

- **Apply** uses the changes now and keeps the dialog open.
- **OK** applies and closes.
- **Cancel** closes without changing anything that was not applied yet.
- **Help** opens the guide for the category you are looking at.

A setting you changed gets an accent bar on its left and a reset arrow. Click the arrow to
put that one setting back to its default. A value that cannot be used (for example an empty
tool prefix) is marked in red with the reason, and Apply and OK stay disabled until you fix it.

## Settings that need a restart

Most settings take effect as soon as you apply them. **Interface size** is the exception:
Qt fixes the interface scale when ForgeM starts. When you change it, a banner says which
size you chose and which one is in use until the next start.

![The restart banner after choosing 125 %](../assets/screenshots/prefs-restart-dark.png#only-dark)
![The restart banner after choosing 125 %](../assets/screenshots/prefs-restart-light.png#only-light)

## Editor options in practice

=== "Indentation"

    With **Insert spaces instead of tabs** on and **Tab width** 4, pressing ++tab++ inserts
    four spaces. Turn it off and ++tab++ inserts a tab character. Existing tabs in a file
    are never converted.

=== "Saving"

    **Line endings when saving** is *Preserve* by default. A file that came from Windows
    with CRLF endings is saved with CRLF again, so version control shows no false changes.
    Choose LF or CRLF to convert every saved file. **Remove trailing spaces** and **End
    files with a newline** are applied in a single step, so one ++ctrl+z++ undoes both.

=== "Code assistance"

    **Suggest while typing** opens completions after **Suggestion delay**. ++ctrl+space++
    always opens them, even when automatic suggestions are off.

## Reset Category and Restore Defaults

- **Reset Category** resets only the page you are on.
- **Restore Defaults…** resets every preference and every shortcut after asking first.

Neither one touches your recent projects, window layout or installed tools. Changes from
both are applied with Apply or OK like any other edit, so Cancel still undoes them.

## Where settings are stored

Preferences are saved in `settings.json` in ForgeM's configuration folder (`~/.config/forgem`
on Linux). Set `FORGEM_CONFIG_DIR` to use another folder. Upgrading ForgeM keeps the file.
When the file is read, out-of-range numbers are clamped and unknown choices reset to their
default. A value of the wrong type falls back to the default for that one key. Keys ForgeM
does not know are ignored, so one damaged entry never discards the rest.
