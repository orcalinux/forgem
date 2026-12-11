# Sampler stop and owner-death supervision: hosted acceptance

GitHub Actions run `48685056768` tested commit
`5fb93209897139eb6849092118ae8b99f4da9896`, tree
`6eae4a372e51154ef8206bc0f8ae2501b6ce1dcd`. That commit sits on
`ef77adc` (non-blocking live sampler stop). Both commits arrived in one push,
so this is the only hosted run for either; `ef77adc` on its own has no hosted
result, and its sources are verified here as they stand in `5fb9320`.

Workflow: https://github.com/orcalinux/forgem/actions/runs/48685056768

| Runner | Python | Collected | Passed | Failed | Skipped |
|---|---|---:|---:|---:|---:|
| Ubuntu | 3.10, 3.12 each | 1,301 | 1,251 | 0 | 50 |
| macOS | 3.10, 3.12 each | 1,301 | 1,244 | 0 | 57 |
| Windows | 3.10, 3.12 each | 1,301 | 1,199 | 0 | 102 |
| Strict docs and WebEngine | 3.13 | 12 | 12 | 0 | 0 |

All six test jobs ran the unrestricted pytest suite and passed CLI startup and
the UI contract check. The retained excerpts start at pytest's `-rs` summary.

- `tests/test_owner_death.py` (2 cases) and `tests/test_live_stop.py` appear in
  no skip list, so both ran and passed on every interpreter. The owner-death
  test is platform-neutral: it kills a real owner process and checks that the
  engine, its SIGTERM-ignoring helper and the listener are gone while an
  unrelated process survives. Linux and macOS go through the guardian process
  group; Windows goes through the kill-on-close Job Object.
- All 29 debugger lifecycle cases still run natively on all three platforms.
- The one new skip on macOS and Windows is
  `test_foundation_safety.py:532` ("emulates macOS killpg from /proc"). It
  emulates macOS EPERM semantics from Linux `/proc` and runs on both Ubuntu jobs.
  The native macOS group-cleanup paths ran in the real owner-death and
  foundation tests.
- Hosted runners have no Renode, QEMU, Arm GCC or physical probe. Real-engine
  evidence for these sources is the local Linux run `owner-death`
  (`final-full-run.txt`: 1,300 passed, 1 skipped). No hardware was used.

This run does not cover the documentation-only commit that records it.
