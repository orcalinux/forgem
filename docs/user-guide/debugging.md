# Debugging

For source, function, temporary, conditional and data breakpoints, see
[Breakpoint management](breakpoints.md). The Breakpoints panel is available from
View and the Debug menu exposes shared management commands. The gutter, panel
and persisted project configuration all refer to the same breakpoint intentions.

ForgeM controls an Arm-capable GDB using GDB/MI. GDB connects to OpenOCD, pyOCD or
a compatible simulator GDB server. Configure target/probe settings in Project Options.
Begin with the [debug tutorial](../tutorials/first-debug-session.md).

## Halted inspection

| View | Purpose |
|---|---|
| Variables (Autos / Arguments / Locals / Watch / Globals) | Inspect the selected stack frame and evaluate expressions |
| Call Stack | Select a frame and navigate to source |
| Registers | Inspect core/system/FPU groups and changed values |
| Peripherals | Decode safe register reads through a matching SVD |
| Memory | Read explicit address ranges |
| RTOS Tasks | Inspect a supported FreeRTOS kernel snapshot |

## Variables inspector

The **Watch** dock is a grouped variables inspector:

- **Autos** — the variables named on the current source line and the two lines
  around it, found without typing anything. Each row says what it is in the
  **Scope** column: `argument`, `local`, `global` or `static`. Autos reuse the
  values already read for the other groups and show at most eight rows.
- **Arguments** — the parameters of the function in the selected frame.
- **Locals** — the variables that are in scope in that frame. Expanding a
  structure, array or pointer asks GDB for the members lazily.
- **Watch** — expressions you add (for example `g_ticks`, `buf[3]`, `*ptr`,
  `state & MASK`). They are re-evaluated on every halt and when you select a
  different stack frame.
- **Globals & Statics** — a searchable catalogue of data symbols in the project's
  ELF. Type part of a name in the filter box under the tree (the group opens by
  itself), then select a row to read its value. Opening the group does not read
  hundreds of addresses. A global you have read stays
  selected and is re-read at every halt and frame change (up to the 32 most recent),
  while the rest keep saying *select to read*. File-scope statics are addressed
  as `'main.c'::g_seconds`. Rows marked *in function* are statics declared inside a
  function (the compiler names them like `calls.0`); halt in that function and find
  them under **Locals** or **Autos** instead.

Globals and statics never appear under **Locals**: Locals lists only what GDB
reports for the selected frame, so an empty Locals group in `main()` is accurate
when `main()` declares no local variables.

??? example "Why `s_queue` is in Autos but not in Locals"
    In the FreeRTOS example, halt in `main()` on the line
    `s_queue = xQueueCreate(...);`. `s_queue` is declared at file scope as
    `static QueueHandle_t s_queue;`, so it is not a local variable of `main()`.
    Autos lists it with the scope `static` because the current line uses it, and
    typing `s_queue` in the filter finds it under **Globals & Statics**. Before the
    queue is created its value is `0x0`.

![Autos at main.c:71 of the FreeRTOS example: s_queue is a static, Locals is empty](../assets/screenshots/context-vars-dark.png#only-dark)
![Autos at main.c:71 of the FreeRTOS example: s_queue is a static, Locals is empty](../assets/screenshots/context-vars-light.png#only-light)

What Autos reads, and what it does not:

- Only names that GDB reports for the frame, or data objects in the ELF, are shown.
  Keywords, types, functions, enumerators, macros defined in the same file, member
  names after `.` or `->`, and words inside comments or strings are skipped.
- Autos never sends the source text to GDB. Expressions such as `n++` or
  `update(x)` are not evaluated; only the plain variable `n` is read, with no
  side effects.
- A global or static is read automatically only when its address lies inside a
  loaded section of the image (flash or RAM) below `0x40000000`, the start of the
  Cortex-M peripheral range, so a memory-mapped register with read side effects is
  not touched. Select such a row yourself to read it.
- Limits: a macro defined in a header is not recognized as a macro, so if it has
  the same name as a real variable, that variable is listed. A name used on a
  nearby line of another function is listed only if it is also visible here. Two
  statics with the same name in files with the same base name cannot be told
  apart. Analysis covers C and C++ sources only.

While the target runs, the values in every group are the last ones read. Their
group notes say *cached* until the target halts again.

![Arguments, locals and watches from an actual GDB/QEMU session](../assets/screenshots/variables-dark.png#only-dark)
![Arguments, locals and watches from an actual GDB/QEMU session](../assets/screenshots/variables-light.png#only-light)

The header names the current frame (`#1 main() at main.c:31`). Selecting another
row in **Call Stack** re-reads all groups for that frame, so variables from two
functions are never mixed. Each group title carries a short note on its right,
such as *no arguments in this frame* or *none in this function*, so an empty group
always says why it is empty.

![The caller frame selected: main() has no arguments or locals, the watches and the read global stay](../assets/screenshots/variables-caller-dark.png#only-dark)
![The caller frame selected: main() has no arguments or locals, the watches and the read global stay](../assets/screenshots/variables-caller-light.png#only-light)

Each row can be right-clicked for **Add to Watch**,
**Add to Logic Analyzer**, **Inspect Memory**, **Copy name**, **Copy value** and a
**Display format** (natural, decimal, hexadecimal, binary). Watch rows can be
edited (right-click → **Edit watch…**) or removed individually.

??? example "Inspect a structure, an array and a pointer"
    Halt after these objects have been initialized:

    ```c
    typedef struct { int id; unsigned flags; } sample_t;
    sample_t samples[2] = {{1, 3}, {2, 7}};
    sample_t *current = &samples[1];
    ```

    Expand `samples`, then element `1`; expand `current` to inspect the pointee.
    Members are fetched only when expanded. Large objects show at most 100 members
    at a time; watch an explicit expression such as `samples[200]` to inspect a
    later element. Hover an elided value to read it in full.

!!! note "Read-only automatic evaluation"
    Watches reject explicit assignments, increment/decrement and function calls.
    Use the Debug Console for operations you intentionally execute.
    Reading memory-mapped registers can still have hardware side effects; use
    the SVD-aware Peripheral Inspector for register access.

When a value cannot be shown, the value column says why rather than inventing one:
`optimized out`, `not in scope`, `unavailable`. If **Locals** is empty the header
below the group explains whether the target is running, the function has no
locals, the frame has no debug information, or no frame is selected. A failed GDB
request is shown as **could not read variables**, with the original error in a
tooltip; it is not described as an empty function. Empty or failed call stacks
stop requesting data until the next refresh.

Arguments and locals follow the selected Call Stack frame. While the target runs,
values are labelled as cached from the previous halt. Ending debugging removes
live values and retains your watch expressions for the next session. Source-level
debuggers generally cannot determine whether an ordinary local has been initialized;
do not interpret a displayed number as proof of initialization.

Right-click Watch/Locals for plot/memory actions. CPU-register context actions
watch `$name`; CPU registers are not general live-memory signals.

## Execution controls

Continue: ++f5++. Halt: ++shift+f5++. Step over/into/out:
++f10++ / ++f11++ / ++shift+f11++. Toggle breakpoint: ++f9++.
++ctrl+f5++ starts or ends hardware debugging; ++ctrl+shift+f5++ starts simulation.

**Debug → Step Into Instruction** runs one machine instruction (GDB `stepi`).
**Step Over Instruction** does the same but runs a called function to its return
(`nexti`). Neither has a default shortcut; assign one in
**Preferences → Keyboard Shortcuts**.

## Disassembly

**View → Disassembly** (or **Debug → Disassembly**) shows the machine instructions of
the function the program halted in, with each instruction's address and bytes. The
source line each group came from is shown above it in grey; the file-code button in
the panel toggles those lines.

- The green arrow marks the program counter. Select an outer frame in **Call Stack**
  and the arrow marks that frame's return address instead; the header then says
  *Frame #N* and instruction stepping waits until you select frame #0 again.
- The two step buttons in the panel are Step Into and Step Over Instruction.
- Double-click an instruction or source line to open the source. Right-click to copy
  the address, the instruction or the whole listing, or to inspect that address in
  **Memory**.

Stepping inside the same function only moves the arrow: ForgeM asks GDB again only
when execution leaves the listed function. Code that no symbol covers, such as a vector
table or a stripped library, is shown as 64 bytes of raw instructions from the program
counter, and the header says so. While the program runs, the arrow is removed and the
header marks the listing as belonging to the last halt.

GDB decodes whatever bytes sit at an address. Literal pools (constants after a
function's last instruction) therefore show up as instructions that never run.

## Simulation and live data

Renode is preferred for supported whole-chip models; QEMU supports selected machines.
Simulator peripherals and elapsed time can differ from physical boards. Debug Console
shows available simulated UART output.

!!! note "Renode runs in a private network"
    Renode opens its GDB server and Monitor ports on every network interface and has no option
    to limit them to this computer. ForgeM therefore starts Renode in its own private network
    (a Linux network namespace, which needs no administrator rights) and makes those two ports
    available on this computer only. The Output panel says so when the session starts.

    Some systems do not allow private networks for ordinary programs (for example Ubuntu
    with its AppArmor user-namespace restriction). There the Output panel shows a warning that
    names the reachable ports and the reason. Use Renode on a trusted network or block the
    ports in your firewall. QEMU always listens on this computer only.

Watch values represent a stopped context. The [Logic Analyzer](logic-analyzer.md)
uses a separate shared memory channel for live sampling when the backend supports it.
ForgeM has no implemented pyOCD live-memory side channel.

!!! tip "Missing or optimized-out values"
    Build with debug information and select the matching ELF. Use `-O0` when learning
    variable inspection; `-Og` may still optimize some values away. Halt after the
    initialization statement. A local variable may have no stable address during execution.
    [Troubleshooting](../troubleshooting/index.md) lists specific checks.
