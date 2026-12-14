# Independent M3.3c validation

14 December 2026 (UTC). Validation ran in a detached worktree based on the exact
implementation commit. The main worktree's audit files were outside the review.

| Gate | Result |
|---|---|
| Hosted identity | The GitHub API independently confirmed attempt 1, terminal success and all eight job IDs on `03fbf82645c0339467b0bac4d120b9936ffb7b98`. |
| Source identity | All 399 source digests match the Git blobs at tree `8e786797f50a6e794e4cd673b2cb6bb72cb5dd8e` after CRLF normalization. The staged local full-suite tree differs only in evidence records and the handoff. |
| Evidence integrity | All ten hashed transcripts and metadata files match their recorded digests. The total of the individual skip entries agrees with the summary for each job. Raw runner logs were kept locally and only sanitized pytest results were retained here. |
| Registry and docs | 82 valid tasks, generated roadmap current, 24 registry tests passed and strict MkDocs build passed. |
| Acceptance | The Linux lifecycle tests ran in the pinned Ubuntu job. The original criteria and R1–R7 are mapped in `README.md`. The pinned FreeRTOS cases remain skipped, and native Win/macOS engine coverage and physical hardware remain unverified. |

Manifest SHA-256 `6282b2a8c694c40bf1c3a276a67f158924424b037a951c93192e179a07c880ab`.
