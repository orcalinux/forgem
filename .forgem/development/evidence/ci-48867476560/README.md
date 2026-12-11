# CMD-01: initial hosted run (failed: platform-native shortcut text in the generated reference)

GitHub Actions run `48867476560` tested commit
`2c1792f9b25e2d0562a442d3597361fe548e2b80`, tree
`74b66cd570bd3e3311f882e0aa68a3e661d8976d`
(`feat(cli): share one command catalog between the GUI, palette and CLI`).

Workflow: https://github.com/orcalinux/forgem/actions/runs/48867476560

| Runner | Python | Passed | Failed | Skipped |
|---|---|---:|---:|---:|
| Ubuntu | 3.10 and 3.12, each | 1,333 | 0 | 51 |
| macOS | 3.10 and 3.12, each | 1,325 | **1** | 58 |
| Windows | 3.10 and 3.12, each | 1,280 | 0 | 104 |
| Strict docs and WebEngine | 3.13 | 12 | 0 | 0 |

Two of seven jobs failed. Both failures are
`tests/test_commands.py::test_the_generated_command_reference_is_current`, and
no other test failed on any job. The skip counts equal those of run
`48764656408`. `jobs.json` is the run metadata; the job logs are excerpts from
the failure section to the result line, with runner work, home and temporary
paths replaced by `<work>`, `<home>` and `<tmp>`.

## The failure

`scripts/gen_commands_doc.py` wrote each default shortcut with
`QKeySequence.toString(QKeySequence.NativeText)`. Native text is the
platform's own spelling: `Ctrl+Shift+N` on Linux and Windows, `⇧⌘N` on macOS.
The committed `docs/reference/commands.md` was generated on Linux, so on macOS
the freshness test, new in CMD-01, rendered a different page
(`macos-py3.10.txt`, `macos-py3.12.txt`). The generator, not the registry, was
wrong: a committed reference page has to be the same on every platform.

## Correction

The next commit makes the generator write `QKeySequence.PortableText`, which
Qt defines as platform-independent, and adds one sentence to the page saying
that on macOS Ctrl is ⌘ Command and Alt is ⌥ Option. On Linux the table is
unchanged, because native and portable text agree there. The freshness test is
unchanged. On-screen labels and tooltips keep native text, which is correct for
a running application.

## Evidence-commit run

Run `48768691936` on the previous evidence-only commit `289a5e8` passed docs,
both Ubuntu and both Windows jobs. Both macOS jobs were cancelled after 15
minutes without running a step: GitHub annotated them "The job was not acquired
by Runner of type hosted even after multiple attempts" with a macOS arm64
capacity notice. That run is not counted as macOS verification of anything.
`289a5e8` changed only tracking and documentation; the code it carries was
verified by run `48764656408` on `7945fe5`.
