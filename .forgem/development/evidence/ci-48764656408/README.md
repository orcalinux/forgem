# ENG-01 discovery ownership: hosted acceptance

GitHub Actions run `48764656408` tested commit
`7945fe53d833ba21b9c177a8304096864a1eb87d`, tree
`ad2bf86eedd17b0a7026e63f428797a758e0556a`
(`test(ui): make discovery responsiveness tests deterministic on slow runners`).
Its parent `e81ec633a15024c75d2e348fe9aa7db2c039356d` holds the production change
(`fix(engines): own POSIX probes with the guardian and find tools off the GUI thread`).
All seven jobs succeeded on attempt 1. The workflow matrix is unchanged.

Workflow: https://github.com/orcalinux/forgem/actions/runs/48764656408

| Runner | Python | Collected | Passed | Failed | Skipped |
|---|---|---:|---:|---:|---:|
| Ubuntu | 3.10 and 3.12, each | 1,358 | 1,307 | 0 | 51 |
| macOS | 3.10 and 3.12, each | 1,358 | 1,300 | 0 | 58 |
| Windows | 3.10 and 3.12, each | 1,358 | 1,254 | 0 | 104 |
| Strict docs and real WebEngine | 3.13 | 12 | 12 | 0 | 0 |

`jobs.json` is the run metadata. The job logs are excerpts from the skip summary to
the result line (plus the UI contract line), with runner work, home and temporary
paths replaced by `<work>`, `<home>` and `<tmp>`. With line numbers ignored, the skip
inventory of every test job is identical to the accepted run `48701688000`: no
new skip.

## What ran

- All 11 `tests/test_tool_discovery_async.py` cases ran on all six OS/Python
  jobs. They include the corrected gate-based checks that the main window and the
  About dialog are built before any tool search runs.
- `tests/test_owner_death.py` ran without skips everywhere, including the case
  that kills ForgeM during a version probe and expects the probed tool's tree to
  be gone. Linux and macOS use the guardian-owned process group. Windows uses the
  kill-on-close Job Object.
- On every job, all 29 debugger lifecycle cases, the direct MI catalog cases, the
  sampler stop cases and the portable attach cases ran without skips.
- The native Windows Job Object case ran on both Windows jobs.

The real QEMU attach case and the real-tool health cases skip because the runners
lack QEMU, Renode, Arm GCC and GDB. Windows also skips the POSIX process-group and
shell-wrapper cases, as before.

The failed first run of the production commit, `48760386346`, is retained in
`ci-48760386346/`. Its only failure was one test's wall-clock and tick-count
proxies, and `7945fe5` replaced them with deterministic gates.

## Local evidence

Local Linux evidence for the same production sources is in
`eng01-discovery-ownership/`. That run used real Renode, QEMU, Arm GCC and GDB.
The deterministic test correction was run five times normally and three times
with every core busy. Against parent `29acd21` the corrected tests fail as
intended. There was no physical attach and no flashing.

The ENG-01 acceptance review is in `eng-01-review.md`. `manifest.json` lists
CRLF-normalized SHA-256 digests of the committed blobs at `7945fe5` for every
bound source and test, plus the artifact digests of this folder.
`POST_RECORD.md` is the separate validation receipt. It is written after the
manifest it validates and is therefore not listed in it.
