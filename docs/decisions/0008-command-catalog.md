# 0008 One command catalog for the GUI, the palette and the command line

**Status:** Accepted (CMD-01; verified in hosted run 48873547777)

## Context

ForgeM has two command surfaces. The GUI registers about 135 commands in
`forgem.ui.actions.ActionRegistry` (stable IDs such as `build.rebuild`, shortcuts, Help
topics, and the Ctrl+Shift+P palette). The command line defines its subcommands in
`forgem.cli.build_parser`. Before CMD-01 the two shared nothing:

* nothing told a user which command line does what a GUI command does, and the palette
  could not find a command by it;
* subcommand summaries existed only as argparse literals, so the generated reference
  (`docs/reference/commands.md`) covered the GUI only and `docs/reference/cli.md` was
  hand-written with no check that it listed every subcommand;
* an installation report needed three commands (`toolchain`, `engines`, `devices`) and
  only `toolchain` had machine-readable output and exit codes.

The original directive section for CMD-01 (§29) is unavailable. The scope below follows the
task title, the `PRODUCT_VISION.md` automation/CLI row and the existing code.

## Decision

1. **A Qt-free catalog** in `forgem/core/commands.py`: one `CliCommand` per subcommand
   (stable ID `cli.<name>`, `--help` summary, Help topic), and `GUI_EQUIVALENTS`, which maps
   a GUI command ID to the command line that does the *same* work. Interactive GUI
   commands without a headless equivalent (for example **Start in Simulator**, which opens a
   debug session; `forgem simulate` runs headless) have none. The catalog checks itself
   (`problems()`).
2. **The command line builds its help from the catalog** (`cli._add`). A subcommand that
   is not catalogued cannot be added.
3. **The GUI attaches the catalog to its registry.** `ActionRegistry.register` stores each
   command's equivalent on `Command.cli`; palette search matches it and the palette detail
   shows it. The GUI registry stays the owner of GUI titles, shortcuts and enablement; the
   catalog does not duplicate them.
4. **`forgem doctor`** reuses `toolchain`'s checks (`cli._check_tools`, one required-tool
   policy and the same `--check` exit codes 0/3/4), the engine registry behind `engines`,
   and the device database. It starts no engine, probe or build. `devices --json` gives the
   device database to automation.
5. **The reference is generated and checked.** `scripts/gen_commands_doc.py` writes both
   tables (GUI commands with their command line; subcommands with their GUI commands).

## Consequences

* A new subcommand must be catalogued, and a new GUI command with a headless equivalent
  should be mapped; tests fail when the catalog names a GUI command that is not registered,
  when a listed command line does not parse, or when the reference is stale.
* Commands are not yet executable by ID from a script, and extensions cannot contribute
  commands. That belongs to the extension work (EXT-01/EXT-02), which can build on these
  stable IDs.

## How it is checked

`tests/test_commands.py` (catalog consistency, parser parity, every mapped GUI command
registered in the production window, parseable command lines, palette search and detail,
reference freshness, `devices --json`) and `tests/test_health_integration.py` (`doctor`
agrees with `toolchain` on every exit code and redacts the home folder).
