# Phase 04 maintenance proposal (planning only)

**Status:** proposed on 29 December 2026 during M4.0.

- The owner approved this track for **planning only**. Each item needs its own approved scope before implementation.
- It uses existing task IDs only: REL-01 and QA-01. Both stay IMPLEMENTING.
- Nothing here changes the workflow, tests or thresholds yet.
- It is separate from the EVT-01 design in the [Phase 04 specification](phase-04-specification.md).

## REL-01: GitHub Actions runtime maintenance

### Evidence

Read on 29 December 2026.

- **Current pins (`.github/workflows/ci.yml`):** `actions/checkout@v4` (three jobs), `actions/setup-python@v5` (three jobs), `actions/cache@v4` (real-engine job).
  - Pins are by major tag, not commit SHA.
  - The workflow has no top-level `permissions:` block.
- **Hosted run `52614001023` on `3d5b742` annotations** (read through the GitHub API):
  - "Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on Node.js 24: actions/checkout@v4, actions/setup-python@v5" (six jobs).
  - The same warning on the real-engine job also names `actions/cache@v4`.
  - The jobs pass, but they run these actions under a runtime their authors did not target.
- **GitHub changelog.**
  - Node 20 deprecation was announced on 19 September 2025. Node 24 became the forced default in June 2026.
  - A changelog entry dated 23–24 September 2026 says Node 20 is no longer available and the opt-out is gone.
  - The exact dates come from search results and include editor's notes that moved them; they are not contractual.
- **Official releases** (GitHub API; `runs.using` read from each tag's `action.yml`):

| Action | Pinned (runtime) | Latest | First Node 24 major | Notable changes since the pin |
|---|---|---|---|---|
| `actions/checkout` | v4 (`node20`; v4.4.0 is still `node20`) | v7.0.1 (`node24`), commit `3d3c42e5aac5ba805825da76410c181273ba90b1` | v5.0.0 (runner ≥ 2.327.1) | v6 stores persisted credentials in a separate file. v7 refuses to check out fork pull requests for `pull_request_target` and `workflow_run` (this workflow uses neither) and moved to ESM |
| `actions/setup-python` | v5 (`node20`) | v7.1.0 (`node24`), commit `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` | v6.0.0 | v7 removed the `pip-install` input (unused here). v7.1 adds `mirror` inputs. `cache: pip` remains |
| `actions/cache` | v4 (`node20`) | v6.1.0 (`node24`), commit `55cc8345863c7cc4c66a329aec7e433d2d1c52a9`; v5.1.0 also maintained | v5.0.0 (runner ≥ 2.327.1) | v6 moved to ESM. Cache keys and paths are unchanged in the release notes |

### Proposal

1. In one REL-01 commit, move to `checkout` v7, `setup-python` v7 and `cache` v6.
   - Pin each by **full commit SHA**, with the version in a comment.
   - Hosted runners meet the 2.327.1 minimum. ForgeM uses no self-hosted runner.
2. Add `permissions: contents: read` at the workflow level. The jobs only read the repository.
3. **Python 3.10.** CPython 3.10's planned end of life was October 2026, and setup-python v7 removed EOL versions from its *test fixtures*.
   - Before the change, confirm that `python-version: "3.10"` still resolves on all three runner images.
   - If it does not, the owner decides the supported interpreter floor. The upgrade must not drop 3.10 silently.
4. Keep the real-engine cache key and the re-verification of archives before extraction (Phase 03 rule).
5. **Acceptance:**
   - The hosted run on the exact commit shows **no** Node.js 20 deprecation annotation.
   - All eight jobs pass, or runner-capacity jobs are retried with the failed attempt kept.
   - Test totals and skips match the previous run, apart from disclosed differences.
6. **Supply chain.** SHA pins stop silent tag moves. Updating them is a deliberate commit; a Dependabot `github-actions` configuration is optional and needs owner approval.

## QA-01: FreeRTOS in the real-engine job

### Evidence

- The FreeRTOS real-engine tests skip when `ARM/CMSIS-FreeRTOS/*/Source/tasks.c` is missing under the packs folder (`tests/test_real_simulation.py:59`, reason "ARM.CMSIS-FreeRTOS pack not installed"). M3.5 hosted run `49243788588` reported six FreeRTOS skips in the pinned engine job.
- ForgeM's own installer (`forgem/packs/components.py`) downloads the newest version from the configured pack index unless a version is given. CI must not depend on "newest".
- **Upstream (GitHub API):**
  - The latest release of `ARM-software/CMSIS-FreeRTOS` is `v11.3.3` (30 November 2026). Its asset `ARM.CMSIS-FreeRTOS.11.3.3.pack` is 6,308,618 bytes, and GitHub reports `sha256:edba5e0d13aa3bd2550a739d90fa9ddfe15128c05a98b45545f95466c6a58d7b`.
  - The pack's `.pdsc` names `https://www.keil.com/pack/` as its URL.
- **Independent check (M4.0, hashing only, nothing extracted or installed):**
  - The same file was downloaded from GitHub and from `https://www.keil.com/pack/ARM.CMSIS-FreeRTOS.11.3.3.pack`.
  - Both were 6,308,618 bytes with the SHA-256 above.
- **License:** `LICENSE` at `v11.3.3` reads `SPDX-License-Identifier: Apache-2.0 AND MIT`. The CMSIS extensions are Apache-2.0, and the FreeRTOS kernel is MIT. GitHub's detector shows `NOASSERTION` because the file combines two licenses.

### Proposal

1. Pin `ARM.CMSIS-FreeRTOS` **11.3.3** in the real-engine preparation script, with the SHA-256 above committed in the repository. Do not fetch a checksum at install time.
2. Download from the GitHub release, with the Keil URL as the fallback, into the existing archive cache. Verify the hash again before extracting, then install into the job's `FORGEM_TEST_PACKS` folder through ForgeM's normal pack installer. Do not unzip by hand.
3. Record the version, source, license and hash in the job log and in the testing documentation.
4. A download or hash failure **fails the preparation step**. It does not turn into a skip. A skip stays legitimate only where the pack is genuinely not provided, for example the portable jobs.
5. **Acceptance:** in the pinned engine job, the six FreeRTOS tests run and pass on the exact commit. Their names and counts are listed. No other skip changes.
6. **Open question for the owner:** the FreeRTOS template currently uses whatever pack the user installed. Should the CI pin also become the default the template recommends? A pin in CI alone does not change user projects.

## QA-01: intermittent Windows event-loop stall

### Evidence

- In hosted run `49208667047` (Windows, Python 3.12), `tests/test_tool_discovery_async.py::test_starting_a_build_waits_for_the_tools_without_blocking` measured a worst gap of **0.439 s** between 10 ms Qt timer ticks. The bound is 0.25 s.
- The gap fell in the 0.817 s between releasing the held discovery and the build start.
- The local Linux measurement found little GUI-thread work in that interval: `_tools_found` took 8–11 ms, and the longest GC took 35 ms.
- The assertions now report where the worst gap fell and which garbage collections overlapped it.
- No product cause has been found, and the bound is unchanged (`.forgem/development/evidence/m3-3b/failed-49208667047/README.md`).

### Proposed bounded investigation

The investigation is limited to two hosted iterations and one local analysis.

1. **Reproduce with data.**
   - A temporary `workflow_dispatch` job (not on push) runs the three stall tests of that module 30 times on Windows with Python 3.10 and 3.12, and once on Ubuntu as a control.
   - It records every gap over 0.1 s with: monotonic time, active Python threads, GC events, process CPU time over the gap, and whether a worker was inside the detector.
2. **Hypotheses to test** (each is a hypothesis, not a finding):
   - Windows default timer resolution or Qt coarse timers.
   - GIL hand-off from the detector worker.
   - Runner contention: CPU steal, antivirus scanning of the test temporary folder.
   - Python 3.12-specific GC behaviour.
3. **Stop rule.**
   - Either a cause is shown and a product or test-harness fix passes 30 repeats on both interpreters, or the data is recorded and the issue stays open with a narrower description.
   - The 0.25 s bound is **never** raised to make CI pass. Retrying is not a fix.
4. **Acceptance:** an evidence folder with the raw gap logs, a conclusion stating cause or no cause, and the known-issues row updated accordingly.

## Sources

- [Deprecation of Node 20 on GitHub Actions runners (2025-09-19)](https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/)
- [Node 20 is no longer available in GitHub Actions (2026-09-24)](https://github.blog/changelog/2026-09-24-node-20-is-no-longer-available-in-github-actions/)
- [actions/checkout releases](https://github.com/actions/checkout/releases), [actions/setup-python releases](https://github.com/actions/setup-python/releases), [actions/cache releases](https://github.com/actions/cache/releases)
- [ARM-software/CMSIS-FreeRTOS](https://github.com/ARM-software/CMSIS-FreeRTOS) and [its v11.3.3 release](https://github.com/ARM-software/CMSIS-FreeRTOS/releases/tag/v11.3.3)
- [Keil pack listing for CMSIS-FreeRTOS](https://www.keil.arm.com/packs/cmsis-freertos-arm/versions/)
