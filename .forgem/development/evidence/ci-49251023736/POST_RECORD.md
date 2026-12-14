# Independent M3.6 final-acceptance validation

14 December 2026 (UTC). Validation ran against the exact commit and the live GitHub API.
The owner's audit files were outside the review.

| Gate | Result |
|---|---|
| Hosted identity | The GitHub API independently confirmed terminal success and all eight job IDs on `e193931914e6d28119ac4434ab5dfc7930181812`. |
| Source identity | All 407 source digests match the Git blobs at tree `e1836d626abf74df1d2b6d20a0fcd5e9dc7bb1d6` after CRLF normalization. |
| Evidence integrity | All ten hashed transcripts and metadata files match their recorded digests. For every job, the sum of the individual skip entries equals the summary's skip count. Raw runner logs stayed local; only sanitized pytest results are kept here. A scan found no home directory, account name, token or secret in the retained files. |
| Registry and docs | 82 valid tasks and generated roadmap current with VS-01 VERIFIED; UI contracts, the strict MkDocs build and 112 focused tests passed on the exported record tree `7a8e8e7`. |
| Acceptance | Ubuntu and macOS each passed one more test than run `49247372562`: the CLI pinned-budget refusal test. Windows skips it with the fail-closed reason, so it counts as skipped, not passed. The pinned Ubuntu engine job passed 95 with six FreeRTOS skips. Native Windows and macOS engines and physical hardware remain unverified. |

Manifest SHA-256 `9d34d9cd4798c570f257ab1344a135ea324dae0315bf941eca601ba0414e569f`.
