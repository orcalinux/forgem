# Guardian-budget fix: hosted run (failed: stale registry)

GitHub Actions run `48693603944` tested commit
`72399ab6ae0c70c11ff1f3fac91d6471bce27710`, tree
`13e8a0029ef19afd56988f10a3d27230c7a6afb6`
(`fix(tests): give the guarded missing-engine start a realistic budget`).

Workflow: https://github.com/orcalinux/forgem/actions/runs/48693603944

| Runner | Python | Passed | Failed | Skipped |
|---|---|---:|---:|---:|
| Ubuntu | 3.10, 3.12 each | 1,278 | 1 | 51 |
| macOS | 3.10, 3.12 each | 1,271 | 1 | 58 |
| Windows | 3.10, 3.12 each | 1,225 | 1 | 104 |
| Strict docs and WebEngine | 3.13 | 12 | 0 | 0 |

Every test job failed the same single test,
`tests/test_task_queue.py::test_registry_is_valid_and_roadmap_is_current`.
`72399ab` changed `forgem/engines/session.py` and
`tests/test_foundation_safety.py` without updating the task registry, so the
CURRENT verifications FND-01, FND-02, FND-03, ENG-01 and ENG-02 no longer
matched their recorded fingerprints. The registry check did its job; the
commit was incomplete. The registry was not run before that commit.

Everything else passed. In particular, on all six jobs
`test_session_start_failure_releases_resources_on_disposal` (the test that
failed in run `48691269090`) passed with its 10 s budget. The new
`test_a_slow_guardian_is_reported_as_a_timeout_and_then_as_the_real_start_failure`
passed on Ubuntu and macOS and is the one additional skip on Windows (it
delays the POSIX guardian with `/bin/sh`).

Correction: commit `3f4d406` marks the five verifications STALE with the
reason and re-renders the roadmap; no test or assertion was changed.
