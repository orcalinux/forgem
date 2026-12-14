# Independent M3.6 provenance-commit validation

14 December 2026 (UTC). Validation ran against the exact commit and the live GitHub API.
The owner's audit files were outside the review.

| Gate | Result |
|---|---|
| Hosted identity | The GitHub API independently confirmed terminal success and all eight job IDs on `7a81332f16d806866f29c738cfda28148a7ddf5d`. |
| Source identity | All 407 source digests match the Git blobs at tree `b24758d7c1f7755204f1f6b192249bebca069ad2` after CRLF normalization. |
| Evidence integrity | All ten hashed transcripts and metadata files match their recorded digests. For every job, the sum of the individual skip entries equals the summary's skip count. Raw runner logs stayed local; only sanitized pytest results are kept here. A scan found no home directory, account name, token or secret in the retained files. |
| Registry and docs | 82 valid tasks and generated roadmap current; UI contracts, the strict MkDocs build and 112 focused tests (records, recording configuration, registry and docs) passed on the exported record tree `15752ad`. |
| Acceptance | The pinned Ubuntu engine job passed 95 with the strengthened `tests/test_real_golden.py` (recorded ELF SHA-256, launch allowlist, `netduino2`, no host path). The local run of the same tests on this tree passed 107 (`../m3-6/focused-7a81332.txt`). Windows skips carry the fail-closed reason. The FreeRTOS cases remain skipped, and native Windows and macOS engines and physical hardware remain unverified. |

Manifest SHA-256 `17294d30944a838dad826198f1441272130b003769cbd7001b79de0936145c25`.
