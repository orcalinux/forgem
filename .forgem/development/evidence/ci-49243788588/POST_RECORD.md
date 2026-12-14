# Independent M3.5 validation

14 December 2026 (UTC). Validation ran against the exact implementation commit and the
live GitHub API. The owner's audit files were outside the review.

| Gate | Result |
|---|---|
| Hosted identity | The GitHub API independently confirmed terminal success and all eight job IDs on `d20f26000e4d6347d9fb42379768ebfaeffbdeb9`. |
| Source identity | All 407 source digests match the Git blobs at tree `e00b91de18b1dd4aa39086210359fd2e91992066` after CRLF normalization. |
| Evidence integrity | All ten hashed transcripts and metadata files match their recorded digests. For every job, the sum of the individual skip entries equals the summary's skip count. Raw runner logs stayed local; only sanitized pytest results are kept here. A scan found no home directory, account name, token or secret in the retained files. |
| Registry and docs | 82 valid tasks and generated roadmap current; the strict MkDocs build and the registry tests passed on the exported record tree. |
| Acceptance | The pinned Ubuntu engine job passed 95, four more than M3.4: the `tests/test_real_golden.py` cases (Renode and QEMU golden workflows and offline reproduction). Windows skips carry the fail-closed reason. The FreeRTOS cases remain skipped, and native Windows and macOS engines and physical hardware remain unverified. |

Manifest SHA-256 `733ad47af2b1d84af45cdb3512e25945be7c1f5ec3ede9a2fc0ab6035a8ecaed`.
