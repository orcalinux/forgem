# Find and Replace

Use the editor bar for the current file, and the dockable Search panel for the
project. Search highlights never change source contents or dirty state.

## Search the current file

Press ++ctrl+f++ for Find or ++ctrl+h++ for Replace. Selected text initializes
the query. ++f3++ and ++shift+f3++ navigate matches; Enter in the search field
also advances. Navigation wraps. Escape dismisses the bar.

![Editor Find and Replace](../assets/screenshots/find-replace-dark.png#only-dark)
![Editor Find and Replace](../assets/screenshots/find-replace-light.png#only-light)

| Toggle | Meaning |
|---|---|
| **Aa** | Match case exactly |
| **W** | Match whole words (`count` excludes `counter`) |
| **.\*** | Regular expression |
| **ML** | Let `.` match line breaks in regex mode |
| **Sel** | Limit matches to the selection present when the bar opened |

The counter shows current and total matches. Invalid regexes show an error and
disable replacement until fixed. Search and replacement fields retain history.

Replace changes the current match; Replace All changes the file or selected scope
as **one Undo step**. Neither saves the file automatically.

### Capture groups

Editor replacement supports `\1`, `\g<1>`, `$1` and `${1}`. For example:

```text
Find:     GPIO(\w)->ODR
Replace:  GPIO$1->BSRR
```

Regex behavior follows Python's regular-expression engine. Zero-length matches
advance safely. Review matches before broad replacement.

## Find in Files

++ctrl+shift+f++ opens project search; ++ctrl+shift+h++ opens project replacement.

![Project search](../assets/screenshots/search-panel-dark.png#only-dark)
![Project search](../assets/screenshots/search-panel-light.png#only-light)

Choose **Project files on disk**, **Project file list**, or **Open editors**.
Include/Exclude accept comma-separated patterns such as `*.c, *.h` or `Drivers/*`.
Results group by file with line, column and a highlighted excerpt; activate one to
open that match. Cancel stops a long search.

Build output (`build`, `out`, `dist`), VCS metadata, `.forgem` backups, caches,
binary objects/firmware, images and archives are excluded. NUL-containing files
and files over 4 MB are skipped. Invalid UTF-8 does not crash searching.

## Replace across files

Preview shows Before/After text. Select individual matches or whole files, then
confirm Replace. Project replacement uses `\1` or `\g<1>`; `$1` is editor-only.

![Replacement preview](../assets/screenshots/replace-preview-dark.png#only-dark)
![Replacement preview](../assets/screenshots/replace-preview-light.png#only-light)

ForgeM skips unsaved editor buffers, read-only files, externally changed files and
files decoded with replacement characters. It backs up changed files under
`.forgem/backups/search-replace-<time>/`, records paths/checksums in `manifest.json`,
then writes through temporary files while preserving permissions. Clean open
editors reload changes. Skipped files and errors are reported.

!!! warning "Recovery differs from single-file Undo"
    Cross-file replacement has no Ctrl+Z undo. Restore original files from the
    reported backup folder, using its manifest. Save unsaved buffers and search
    again rather than overwriting them through stale results.
