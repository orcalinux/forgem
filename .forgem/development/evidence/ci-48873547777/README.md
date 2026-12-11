# CMD-01 hosted acceptance (command catalog, doctor, devices --json)

GitHub Actions run `48873547777` tested commit
`80557e390c9452981d66c77d8718d7da0843f63e`, tree
`05c29a12f6a7a0ddb3a8ab026322385b4036eebe`
(`fix(docs): write command reference shortcuts in Qt's portable form`). Its
parent `2c1792f` holds the CMD-01 implementation. That commit's own run
`48867476560` failed on macOS and is retained in `ci-48867476560/`.

Workflow: https://github.com/orcalinux/forgem/actions/runs/48873547777

| Runner | Python | Passed | Failed | Skipped |
|---|---|---:|---:|---:|
| Ubuntu | 3.10 and 3.12, each | 1,333 | 0 | 51 |
| macOS | 3.10 and 3.12, each | 1,326 | 0 | 58 |
| Windows | 3.10 and 3.12, each | 1,280 | 0 | 104 |
| Strict docs and WebEngine | 3.13 | 12 | 0 | 0 |

All seven jobs passed. Every test job also ran `forgem --help` without a
display and the UI architecture contracts. `jobs.json` is the run metadata; the
job logs are excerpts from the skip summary to the result line, with runner
paths replaced by `<work>`, `<home>` and `<tmp>`.

## Skips

Each job's skip list equals the list in run `48764656408` (the ENG-01
acceptance run) when line numbers are ignored. The only CMD-01-related lines
are the four existing real-tool cases in `tests/test_health_integration.py`
("renode/qemu/gdb/arm-gcc is not installed here"); they moved from line 514 to
559 because doctor tests were added above them. No `tests/test_commands.py` case
skipped. Each OS/Python job passed exactly 26 more tests than run
`48764656408`: the 22 cases of `tests/test_commands.py` and the 4 new doctor
cases of `tests/test_health_integration.py` (45 collected against 41 at
`289a5e8`).

## CMD-01 acceptance review

| # | Criterion | Hosted evidence | Holds |
|---|---|---|---|
| 1 | Qt-free catalog with stable IDs, summaries and Help topics that checks itself (ADR 0008) | Catalog consistency, self-report and stable-ID tests in `tests/test_commands.py`, and `tests/test_architecture.py::test_only_the_ui_package_uses_qt` covering `forgem/core/commands.py`, all six jobs | Yes |
| 2 | `--help` summaries come from the catalog; an uncatalogued subcommand cannot be added | Parser/catalog equality tests on six jobs, and `forgem --help` without a display | Yes |
| 3 | GUI commands carry their headless equivalent; the palette matches it and shows it without moving the list | Registry and palette tests (offscreen) on six jobs; light and dark captures in `cmd-01/` | Yes |
| 4 | `forgem doctor` with `--json`, `--redact` and `toolchain`'s `--check` exit codes and policy; starts nothing | Doctor tests for exit codes 0/3/4, redaction and JSON shape on six jobs; real installed-tool comparison on local Linux in `cmd-01/doctor-vs-toolchain.txt` | Yes |
| 5 | `forgem devices --json` exposes the device database | `test_devices_json_lists_the_device_database` on six jobs | Yes |
| 6 | Generated command reference, with a test that fails when it is stale | The freshness test failed on macOS in run `48867476560` (platform-native shortcut text) and passed on all six jobs here after the generator moved to portable text | Yes |

CMD-01 is VERIFIED on this run.

## Limits

- Hosted runners have no real simulation engines, GNU Arm tools or probes. The
  real `forgem doctor` comparison against installed Renode, QEMU, GDB and Arm GCC
  is local Linux evidence (`cmd-01/`).
- No physical hardware was used. Running commands by ID from scripts and
  extension-contributed commands remain EXT-01 and EXT-02.
- The acceptance was derived without directive §29, which is unavailable.
