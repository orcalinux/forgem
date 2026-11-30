# Breakpoints

Stop at a source line, function or instruction address, or ask GDB to watch a data
expression. Configured breakpoints belong to the project. Their debugger identifiers
belong only to the current session.

## Stop at a source line

1. Open a source file and click the **leftmost gutter lane**, or press ++f9++.
2. Start debugging. ForgeM installs configured breakpoints before running to `main`.
3. Open **View → Breakpoints** to see locations, types, conditions, actual GDB hit
   counts and installation status.
4. Double-click a source row to open its file.

![Real simulator session halted at an installed source breakpoint](../assets/screenshots/breakpoints-halted-dark.png)

This capture shows an actual Renode/GDB session. **Installed** and **Hits** come
from GDB; a saved breakpoint alone does not prove that the target can stop there.

Line numbers select source lines; the separate execution-arrow and diagnostic lanes
do not toggle breakpoints. All open editors share a line-number capacity of at least
three digits. Opening a larger file expands every gutter together. Capacity stays
expanded until the editor workspace is recreated, avoiding movement during tab switches.

## Enable, disable and edit

Uncheck a row to disable it without deleting its configuration. ++ctrl+f9++ toggles
the breakpoint at the editor cursor. A disabled breakpoint uses an outline marker.
Right-click the gutter marker or a panel row and choose **Breakpoint Properties**.
The Debug menu also provides these actions.

Properties include **Enabled**, **Condition**, **Ignore next hits**, **Remove after
first hit**, and an optional **hardware execution** request.

![Breakpoint Properties with a source location and condition](../assets/screenshots/breakpoint-properties-dark.png)

```c title="Example source"
for (;;) {
    ++g_counter;   // Break here, then set condition: g_counter == 5
}
```

A condition uses **GDB expression syntax**. Avoid function calls, assignments and
increments: GDB may execute them when testing the condition. ForgeM does not evaluate
conditions itself. An invalid update reports the debugger error and restores the
previous configuration; failed rollback is reported explicitly.

**Ignore next hits** is separate from **Hits**. Hits comes from GDB's `times` field;
ForgeM does not invent a counter or a hardware resource limit. Counts reset when a
new debugger process installs the breakpoint. Target reset alone may retain them.

## Function, address and temporary breakpoints

Use the **+** in Breakpoints or **Debug → Add Breakpoint**:

| Type | Example | Behavior |
|---|---|---|
| Function | `process_sample` | GDB resolves symbols, possibly to several locations |
| Instruction address | `0x08000100` | Stops at the requested instruction address |
| Source line | Source file and line | GDB may resolve to the next executable line |
| Data watchpoint | `g_counter` | Requests a write, read or access watchpoint |

Select **Remove after first hit** for a temporary execution breakpoint. Temporary
breakpoints are never restored in the next session.

When halted, **Debug → Run to Cursor** (++ctrl+f10++) installs a temporary source
breakpoint and continues. ForgeM removes that temporary request at the next stop,
including when another breakpoint stops execution first. Session termination also
discards it. Failure to install never continues the target.

## Hardware requests and pending locations

!!! warning "Hardware capabilities depend on the target"
    A checkbox is a request to GDB, not proof that a target supports it. Read and
    access watchpoints, hardware execution slots, alignment and resource limits vary
    with the target and probe. GDB errors are shown in the row tooltip and Output.
    Simulator acceptance does not verify physical hardware.

Unresolved execution locations use GDB's pending-breakpoint support. The panel shows
**pending** rather than claiming installation. GDB may resolve them after symbols
become available. Multi-location details remain in the row tooltip.

Breakpoint changes made while the target runs show **queued** and are applied when
it next halts. Existing enabled/disabled markers show the requested configuration;
the panel's status distinguishes queued changes from acknowledged installation.

## Persistence and changed source

Project session data saves source locations, enabled states, conditions, ignore
counts and types. GDB numbers and hit counts are not persisted.

Line markers follow ordinary insertions, deletions and line moves in open editors.
If source changes while an image is loaded, affected breakpoints show **source
changed**. Stop, rebuild and restart before trusting those locations. ForgeM does
not reinstall a moved source breakpoint against an old image.

Deleted or renamed files require updating the configured source location. Automatic
rename tracking and durable content anchors across external edits are not provided.
Always inspect pending/error states after changing source outside the editor.

## Troubleshooting

- **Saved:** no active installation yet. Start debugging.
- **Queued:** waiting for a halted target or another breakpoint operation.
- **Pending:** GDB has not resolved the location.
- **Error:** open the tooltip and Output for the debugger's exact explanation.
- **No stop:** check Enabled, Condition, Ignore next hits, and whether the loaded
  image matches your source.

See [Debugging](debugging.md), [Source editor](editor.md) and
[target capabilities](../reference/capabilities.md).
