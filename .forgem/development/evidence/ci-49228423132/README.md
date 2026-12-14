# M3.4: initial hosted run (failed: Windows-only defects in the capture code and one test fixture)

GitHub Actions run `49228423132` tested commit
`d204a15c341dbf91891bf089e69cf49d3ecced72`
(`feat(renode): capture raw trace and peripheral logs (M3.4)`).

Workflow: https://github.com/orcalinux/forgem/actions/runs/49228423132

| Job | Result |
|---|---|
| Offline documentation and rendering | 12 passed |
| Ubuntu real engines (pinned) | 91 passed, 6 skipped |
| ubuntu-latest · Python 3.10 and 3.12, each | 1572 passed, 66 skipped |
| macos-latest · Python 3.10 and 3.12, each | 1560 passed, 78 skipped |
| windows-latest · Python 3.10 and 3.12, each | **4 failed**, 1462 passed, 172 skipped |

Two of eight jobs failed. Both Windows jobs failed the same four tests in
`tests/test_renode_capture.py`. No other test failed on any job. `run.json`
and `jobs.json` are the run metadata. Each job file is the pytest result
line; the Windows files run from the failure section to the result line. Runner
work, home and temporary paths are replaced by `<work>`, `<home>` and `<tmp>`.

## The failures

1. `test_owned_config_preserves_safe_settings_and_never_writes_the_source`,
   `test_recorded_uart_only_keeps_the_compatible_logging_settings` and
   `test_installation_config_is_used_before_the_profile` raised
   `AttributeError: module 'os' has no attribute 'O_NONBLOCK'` in
   `forgem/core/renode_capture.py`. The configuration reader used
   `os.O_NONBLOCK` unconditionally, and Windows has no such flag. The same
   reader also opened the file without `O_BINARY`. On Windows that is a
   text-mode descriptor, which would rewrite CRLF and stop at Ctrl-Z, so the
   recorded `user_file_sha256` would not have covered the file's real bytes.
2. `test_a_native_line_is_kept_byte_for_byte_and_other_logs_are_filtered`
   stored `\r\r\n` where the source line ended in `\r\n`. The test opened its
   destination without `O_BINARY`, so the Windows C runtime expanded `\n` on
   write. The fixture was wrong, not the code under test: production record
   files are opened through `forgem/core/fsafe.py`, which always adds `O_BINARY`.

Recording itself fails closed on Windows, so no Windows user could reach these
paths through a recorded run. The portable tests still have to pass there.

## Correction

The next commit opens the configuration with `O_NONBLOCK` only where the
platform defines it, and always with `fsafe.O_BINARY`. The test fixture now opens
its destination the way production does, and the assertion is unchanged. A new
test hashes a CRLF configuration that has a byte-order mark and a Ctrl-Z
comment. It requires the provenance hash to equal the SHA-256 of the raw bytes and
the key after the Ctrl-Z to be read.

This run is not counted as verification of M3.4. Its passing real-engine job
exercised code that the correction changes.
