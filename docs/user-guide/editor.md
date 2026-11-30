# Source editor

The editor uses a configurable monospaced font with synchronized line numbers,
breakpoint gutter, current-line indication and transient diagnostics.
See [appearance and zoom](../tutorials/customize.md) for sizing.

## Gutter and source alignment

From left to right, the gutter reserves separate lanes for **breakpoints**, the
**execution arrow**, **line numbers**, and **diagnostics**. Click the breakpoint lane
to toggle a stop, or press ++f9++. Clicking a line number selects its line.
Right-click a marker to enable/disable it, edit its properties or Run to Cursor.
See [Breakpoint management](breakpoints.md) for conditions, persistence and limitations.

All open files share enough line-number space for the largest open document, with
a minimum capacity of three digits. Opening a larger file grows the gutters
together. Capacity stays expanded until the editor workspace is recreated, so
switching files does not shift the source horizontally. Zoom and font settings
update the lanes together; markers do not change source alignment.

## Everyday editing

Undo/Redo, clipboard commands and Select All follow Qt's platform conventions.
Edit also offers Go to Line, Go to Definition, Back/Forward history, comment
toggling, line operations and code suggestions. Definitions and suggestions depend
on the current project index; variable hover values require a halted debug session.

| Operation | Default shortcut | Behavior |
|---|---|---|
| Duplicate line or selection | ++ctrl+d++ | Copies the current line or selection |
| Move lines | ++alt+up++ / ++alt+down++ | Moves selected lines and their breakpoints |
| Delete line | ++ctrl+shift+k++ | Removes selected lines and associated breakpoints |
| Indent / outdent | ++ctrl+bracket-right++ / ++ctrl+bracket-left++ | Adds/removes one indentation level |
| Matching bracket | ++ctrl+shift+m++ | Jumps from a neighboring bracket to its partner |
| Word wrap | ++alt+z++ | Wraps display without editing source |

Tab indents a multiline selection; Shift+Tab outdents. Line operations are one Undo
step and apply only when a source editor has keyboard focus, so other controls keep
their own keys. **View → Show Whitespace** displays spaces/tabs without changing files.

## Inspect and navigate

Right-click a source variable or selection to add a watch, request a plot or inspect
its address in Memory. Plotting requires a resolvable global/address and supported
transport; arbitrary C expressions are not general live signals.

Hover cards, completion and signature hints dismiss when their context disappears:
tab switch, editor close, application deactivation, minimization or Escape.

!!! note "Current limits"
    Code folding, Find References and hiding line numbers are not currently available.
    The indexed completion system is not a complete C/C++ language server.

Search is documented separately in [Find and Replace](find-replace.md).
