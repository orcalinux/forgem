# Independent M3.4 validation

14 December 2026 (UTC). Validation ran on an exported tree built from `91617c9`
plus only the M3.4 record files (tree `dbcc84d` before this note). The M3.5 working
changes and the owner's audit files were outside the review.

| Gate | Result |
|---|---|
| Hosted identity | The GitHub API independently confirmed terminal success and all eight job IDs on `91617c91665e4942310bb07e8cf164273e55c445`. |
| Source identity | All 402 source digests match the Git blobs at tree `a7f5819bc259e924e03289a0bc0de49513864e92` after CRLF normalization. |
| Evidence integrity | All ten hashed transcripts and metadata files match their recorded digests. For every job, the sum of the individual skip entries equals the summary's skip count. Raw runner logs stayed local; only sanitized pytest results are kept here. A scan found no home directory, account name, token or secret in the retained files. |
| Registry and docs | 82 valid tasks, generated roadmap current, 24 registry tests passed and strict MkDocs build passed. |
| Correction lineage | The failed run `49228423132` on `d204a15` is kept unchanged in `ci-49228423132/`. The correction did not alter any assertion. |
| Acceptance | AC6 trace capture and the AC3 provenance path ran against real Renode 1.17.1 in the pinned Ubuntu job (`tests/test_real_renode_capture.py`). The FreeRTOS cases remain skipped. Native Windows and macOS engines and physical hardware remain unverified, and recording fails closed on Windows. |

Manifest SHA-256 `182960f36eaaab7b047aee3256486cb53222671834560dae735b1d1b234d30e7`.
