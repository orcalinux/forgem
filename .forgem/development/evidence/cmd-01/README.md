# CMD-01: one command catalog for the GUI, the palette and the command line

Local Linux evidence (Debian 13, Python 3.13.5, Qt 6.12) for the CMD-01 working tree on
parent `289a5e8`. It was tested on a clean export that leaves out the user's `/audit/`
`mkdocs.yml` line and the untracked `docs/audit/`. Directive §29 is unavailable. The
acceptance in `.forgem/development/tasks.json` was derived from the task title,
the `PRODUCT_VISION.md` packages/automation row and the existing code. ADR 0008
records the design.

| File | What it shows |
|---|---|
| `full-suite.txt` | Final full run on the final source tree: **1,384 collected, 1,383 passed, 0 failed, 1 skipped** (native Windows Job Objects), 658 s |
| `full-run1-stale-roadmap.txt` | The previous full run on the same sources: 1 failed, 1,382 passed. `test_registry_is_valid_and_roadmap_is_current` correctly caught that `MASTER_ROADMAP.md` had not been re-rendered after the CMD-01 registry edit. It was rendered and the suite was run again |
| `full-run0-interrupted.txt` | An earlier attempt on the same tree whose shell session was terminated (SIGTERM) at 26%, with no test failure recorded. It was rerun detached |
| `full-before-adr-wiring.txt` | Full run before the ADR index, nav and icon entries were added: 1,383 passed, 1 skipped |
| `focused.txt` | Catalog, doctor, CLI, capability and docs tests: 90 passed |
| `mutation-checks.txt` | The new tests fail as intended against a stale reference, a catalog entry naming a nonexistent GUI command, and a palette detail without reserved height (the list moved from 336 to 352 px) |
| `doctor-real.txt`, `doctor-real-json.txt`, `toolchain-real-json.txt`, `doctor-vs-toolchain.txt` | `forgem doctor` on the real installed tools: Arm GCC 14.2.1, GDB 16.3, OpenOCD 0.12.0, pyOCD 0.13.1, Renode 1.17.1, QEMU 9.2.4 and Make 4.4.1, with the home folder redacted. Its tool answers, required-tool policy and `--check` exit code equal `forgem toolchain`'s, apart from the measured probe durations |
| `cli-help-devices.txt` | `forgem --help` from the catalog and the start of `forgem devices --json` |
| `palette-dark.png`, `palette-light.png` | Palette searched by command line ("forgem build"), in both Cobalt themes. The detail shows the command line under the availability reason |
| `strict-docs.txt`, `verify-help.txt` | Strict documentation build. 404 real Help checks, zero failures, lost replies or renderer terminations |

UI contracts and `git diff --check` passed. `manifest.json` lists the CRLF-normalized
SHA-256 of every bound source and test. They match both the tested export and the
working tree. It also lists every artifact in this folder except itself and
`POST_RECORD.md`, the validation receipt written afterwards.

## Limits

- Local Linux only. The hosted matrix runs on the commit separately.
- `forgem doctor` reports installed tools. A version answer is not proof that a board,
  probe or firmware works. No probe, engine or build is started, and there was no
  physical hardware.
- Commands cannot yet be executed by ID from scripts, and extensions cannot contribute
  commands (EXT-01, EXT-02).
