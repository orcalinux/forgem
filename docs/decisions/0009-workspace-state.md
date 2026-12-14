# 0009 One shared owner for workspace state and session artifacts

**Status:** Accepted (CORE-02; verified on hosted run `48896889658` at `b89b7b2`)

## Context

ForgeM already had Qt-free services for the project file (`forgem.core.project`: format
version 1, atomic save), user settings (`forgem.core.settings`: schema 2 with migration,
recent projects, window layout, workspace trust), build output ownership
(`forgem.core.builder`: `.forgem-artifacts.json`, FND-07) and SVD parsing
(`forgem.svd.parser`). The per-project working state did not have one. Before CORE-02 it
lived in the main window:

* `<project>/.forgem/session.json` had no version, so a later change could not tell old
  files from new ones;
* it was written in place, so an interrupted write could leave half a file, and write
  errors were swallowed (`except OSError: pass`);
* unreadable JSON became an empty session and was then overwritten on the next save;
* the write followed symbolic links, so a project that shipped `.forgem/session.json` as
  a link could make ForgeM overwrite another file the user can write;
* saved files that no longer existed were skipped silently;
* the command line could not read it, and `forgem build <folder>` stopped with "contains
  2 .forgem files" once the IDE had created the `.forgem` state folder.

The task notes say this is shared-service work, not a project-format rewrite. The
original directive section for CORE-02 is unavailable; the scope below follows the task's
two acceptance criteria and the existing code.

## Decision

1. **`forgem/core/workspace.py` owns the workspace state.** `WorkspaceState` is the
   content of `session.json`; `load_session` and `save_session` are the only readers and
   writers. The GUI (`MainWindow._save_session` / `_restore_session`) and the CLI use them.
   Values owned by other components stay theirs: `breakpoint_config` is still written and
   read by `forgem.debug.breakpoints` through `BreakpointManager`, and `visualization` by
   the Logic Analyzer. The workspace service keeps them as opaque JSON.
2. **Versioned persistence.** Files carry `"schema": 1`. A file without a schema (every
   file written before CORE-02) is read without loss as schema 0 and written back as
   schema 1. Keys this version does not know are written back unchanged. A newer schema
   is read as nothing and is never overwritten; that session is not saved.
3. **Fail visibly, never destroy.** Unreadable content (invalid JSON or UTF-8, not an
   object, an invalid schema) is renamed to `session.json.corrupt-<time>` and reported,
   then the project starts with an empty state. If it cannot be renamed, or the file cannot
   be read, the session is not saved. Values of the wrong type are dropped one by one with
   a reason. Write failures raise `WorkspaceError`; the IDE reports each distinct failure
   once in Output and the status bar.
4. **Confined, atomic writes.** The state folder and file must be below the project
   folder with no symbolic link or reparse point on the way (`confined_path`, the check
   FND-07 uses for Clean). A write goes to a temporary file in the same folder, is flushed
   and synced, then replaces the old file with `os.replace`. The builder's ownership
   record uses the same writer, including the partial rewrite at the end of Clean, which
   used to be written in place.
5. **Session artifacts come from existing owners.** `session_artifacts` lists the active
   target's firmware (`.elf`), map, `.hex` and `.bin` as the project computes them, marks
   those that the builder's ownership record (`builder.owned_artifacts`) says ForgeM
   generated, and adds the target's SVD file (optionally parsed with `parse_svd_file`).
   It reports what is missing and never builds, cleans or deletes. `missing_files`
   reports saved open files and breakpoint files that no longer exist.
6. **Project lookup is shared.** `find_project` replaces the CLI's private lookup and
   ignores the `.forgem` state folder.
7. **`forgem session PROJECT`** (catalogued as `cli.session`) shows the saved state, the
   artifacts and every diagnostic; `--json` for automation. It is read-only: an unreadable
   file is reported and left in place. Exit codes: 0 nothing missing, 1 something missing or
   unreadable, 2 the project cannot be opened.

## Consequences

* A new kind of per-project state is added to `WorkspaceState` (and its schema raised with
  a migration when the meaning of an existing key changes), not written by a panel.
* Debug-session logs, Logic Analyzer captures and RTOS observations are not persisted
  today; they are exported to files the user chooses. When a later task persists them,
  their records belong in this service.
* Window layout and recent projects stay in user settings: they are about this computer,
  not the project.
* CORE-02 originally read `session.json` and checked paths on the GUI thread. Phase 03 M3.2
  moves those reads, restored editor text and SVD parsing to a worker. The workspace file
  format and the CLI remain compatible.

## How it is checked

`tests/test_workspace.py` (round trip, schema-0 migration, unknown keys, corrupt,
non-UTF-8, newer and malformed files, refused symbolic links, interrupted and failed
writes, missing files, builder ownership, SVD checks, `forgem session` and the shared
project lookup) and `tests/test_workspace_ui.py` (the IDE reopens state, migrates, keeps
corrupt and newer files, reports missing files and save failures once).
