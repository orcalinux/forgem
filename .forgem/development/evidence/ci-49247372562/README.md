# M3.6 golden provenance assertions

GitHub Actions run `49247372562` passed all eight jobs on commit `7a81332f16d806866f29c738cfda28148a7ddf5d`,
tree `b24758d7c1f7755204f1f6b192249bebca069ad2`. The run and job identities are in `run.json` and `jobs.json`.

| Job | Result |
|---|---|
| Offline documentation and rendering | 12 passed in 46.79s |
| Ubuntu real engines (pinned) | 95 passed, 6 skipped in 299.92s (0:04:59) |
| macos-latest · Python 3.12 | 1636 passed, 82 skipped in 635.23s (0:10:35) |
| ubuntu-latest · Python 3.12 | 1648 passed, 70 skipped in 539.47s (0:08:59) |
| windows-latest · Python 3.10 | 1510 passed, 208 skipped in 945.78s (0:15:45) |
| macos-latest · Python 3.10 | 1636 passed, 82 skipped in 525.27s (0:08:45) |
| ubuntu-latest · Python 3.10 | 1648 passed, 70 skipped in 887.75s (0:14:47) |
| windows-latest · Python 3.12 | 1510 passed, 208 skipped in 741.52s (0:12:21) |

This commit recorded the M3.5 acceptance and strengthened `tests/test_real_golden.py`:
the manifest's `build.elf_sha256` must equal the built ELF, the launch keys must be a
subset of the redaction allowlist, the QEMU board must be `netduino2`, and no host path
may appear in the manifest (VS-01 AC1, QAC2 and QAC3). The Ubuntu real-engine job ran
these tests against the pinned Renode 1.17.1, xPack QEMU 9.2.4-1 and Arm GNU Toolchain
14.2.Rel1 with its bundled GDB, after verifying every pinned archive. The six native
OS/Python jobs ran the portable regressions. Their logs retain each skip and its reason,
including the Windows fail-closed recording cases. The docs job built MkDocs strictly and
ran the real WebEngine checks.

The local gate for this tree is in `../m3-6/focused-7a81332.txt`. The acceptance map is
in `../m3-6/README.md`.

Native macOS and Windows engine runs and physical hardware have no coverage here.
Recording fails closed on Windows. The FreeRTOS cases skip in the engine job.

The retained job transcripts contain only the pytest totals and skip reasons, with
runner paths masked. All run data came from test-authored fixtures. The workflow
uploaded no session records.
