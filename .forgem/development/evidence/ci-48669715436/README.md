# Phase 02C hosted acceptance

10 December 2026. GitHub run `48669715436` tested
`5441643e89d08c9e24f77b6494cda127dd9e8709`, tree
`0bd8b9fdcfa12077a8a50a4f205f13a6053632fa`. The source implementation is
`ef0f002234edaab82894e8bf4997778c5f3f6b66`. The tested correction changes two
test modules and the acceptance records. The earlier run `48666912231` failed
two Linux-specific test assumptions on macOS and Windows. Its logs are preserved
under `../ci-48666912231/`. The production compatibility rules are unchanged.

Workflow: https://github.com/orcalinux/forgem/actions/runs/48669715436

| Job | Python | Collected | Passed | Failed | Skipped |
|---|---|---:|---:|---:|---:|
| Ubuntu | 3.10, 3.12 each | 1,282 | 1,232 | 0 | 50 |
| macOS | 3.10, 3.12 each | 1,282 | 1,226 | 0 | 56 |
| Windows | 3.10, 3.12 each | 1,282 | 1,152 | 0 | 130 |
| Strict offline docs and real WebEngine | 3.13 | 12 | 12 | 0 | 0 |

All six matrix jobs passed CLI startup, the full enabled suite, registry checks
and UI contracts. All probe tests ran on all three operating systems, including
ownership of helper processes after exit and timeout. The native Windows Job
Object foundation case passed on both Windows interpreters. Windows still skipped
all 29 debugger lifecycle cases and the POSIX executable-permission assertion.
Four installed-tool integration cases skipped per matrix job because Arm GCC,
GDB, Renode and QEMU were absent. Each log lists the other existing skips, which
include real-engine workflows, missing build products and OS-specific scenarios.
There is no separate scanner job in this workflow.

The exact corrected staged tree also ran locally on Debian 13 x86-64, Python
3.13.5 and Qt 6.12.0. `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest
-q -rs -p no:cacheprovider` collected 1,282 cases. It passed 1,281 in 628.11 s
with one native-Windows-only skip. The installed Arm GCC 14.2.1, GDB 16.3,
Renode 1.17.1 and QEMU 9.2.4 workflows ran. Hardware and external attach remain
outside this verification. The independent post-record suite on the original
staged tree passed all 56 cases after manifest finalization, and the correction
passed all 24 queue cases after its records were staged. The original failed
`../phase02c/pytest-post-record.txt` is preserved.

GitHub confirms `47234565722` tested Phase 02B implementation `5e0e7be` and
`47237531331` tested evidence commit `eb72529`. Their respective
tree equivalents are `1114373` and `139ef9d`. Run `47241900700` independently
tested `139ef9d`: six jobs succeeded and macOS Python 3.12 was cancelled after no
hosted runner acquired it. The check annotations report a macOS runner capacity
constraint. The historical results have not been reassigned to either equivalent.

This document is subsequent evidence. The manifest hashes the tested commit's
source blobs with CRLF read as LF and the retained evidence artifacts. USER-08's
hosted verification is current for this tested implementation. Phase 02C is
accepted. ENG-01 stays IMPLEMENTING.
