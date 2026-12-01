# Source editor

The editor uses a configurable monospaced font with synchronized line numbers,
breakpoint gutter, current-line indication and transient diagnostics.
See [appearance and zoom](../tutorials/customize.md) for sizing.

## Gutter and source alignment

From left to right, the gutter reserves separate lanes for **breakpoints**, the
**execution arrow**, **line numbers**, **diagnostics** and **folding**. Click the breakpoint lane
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

## Fold code

A chevron in the folding lane marks a line that starts a block. Chevrons appear while
the pointer is over the gutter; a folded line always shows one, plus a **⋯** marker
after its text. Click either to fold or unfold.

| Operation | Default shortcut |
|---|---|
| Fold the block on, or around, the current line | ++ctrl+alt+bracket-left++ |
| Unfold it | ++ctrl+alt+bracket-right++ |
| Fold All | ++ctrl+k++ then ++ctrl+0++ |
| Unfold All | ++ctrl+k++ then ++ctrl+j++ |

The same commands are in **Edit → Folding** and the editor's context menu.

In C, C++ and linker scripts, ForgeM folds `{ }` blocks (a brace on its own line folds
from the declaration above it), multi-line comments, `#if` / `#else` / `#endif`
sections and `#pragma region`. Assembly files fold block comments, preprocessor
sections and region comments.

Folding only hides lines. It does not change the file, its modified mark or Undo.
Go to Line, Find, a search result and the debugger's execution line unfold whatever
hides them. Folds are not saved: reopening a file shows it unfolded.

## Minimap

The strip beside the scroll bar shows the file in miniature, in its syntax colours.
The shaded slider is the part on screen. **Click** to jump there, **drag** the slider to
scroll, or use the mouse wheel over it. Breakpoints show as a red tick; errors,
warnings and the execution line as a coloured band. Folded lines are left out.

Turn it off with **View → Minimap** or **Preferences → Editor → Minimap**. It also hides
by itself when the editor is too narrow to show about 48 columns of code beside it.

## Inspect and navigate

Right-click a source variable or selection to add a watch, request a plot or inspect
its address in Memory. Plotting requires a resolvable global/address and supported
transport; arbitrary C expressions are not general live signals.

Hover cards, completion and signature hints dismiss when their context disappears:
tab switch, editor close, application deactivation, minimization or Escape.

!!! note "Current limits"
    Find References and hiding line numbers are not currently available.
    The indexed completion system is not a complete C/C++ language server.

Search is documented separately in [Find and Replace](find-replace.md).
