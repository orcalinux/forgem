# Independent M4.1 hosted-acceptance validation

30 December 2026 (UTC). Validation used the live GitHub API and the exact committed blobs.
The owner's audit files were outside the review.

| Gate | Result |
|---|---|
| Hosted identity | The API confirmed run `52757385220` completed successfully on `c9b99717b9fef6743083ff88c3068e1d01492a08`, with all eight jobs successful on attempt 1. |
| Source identity | All 421 manifest digests match the Git blobs at tree `d4d94858c0fcb168baadfabfdf67b62ab3dd619c` after CRLF normalization. The manifest covers every source and test bound to USER-08, DEV-01 and CMD-01. |
| Evidence integrity | Every retained job summary agrees with its individual skip entries: Ubuntu 70, macOS 82 and Windows 209 skipped per interpreter, six FreeRTOS skips in the engine job, and none in docs. Raw runner logs stayed local. |
| Privacy | A scan found no home directory, configured account name or email, access token or secret in the retained evidence. The transcripts contain only pytest summaries and skip reasons. All test data is test-authored and deterministic; no user-project records were uploaded. |
| Registry and docs | 82 valid tasks and the generated roadmap are current. USER-08, DEV-01 and CMD-01 pass the registry's CURRENT source-hash checks. The 156 focused registry, documentation and event tests passed, as did strict MkDocs, UI contracts and `git diff --check`. |
| Acceptance | M4.1 passed its hosted exit criterion on `c9b9971`. EVT-01 remains IMPLEMENTING and ADR 0003 remains Proposed. No M4.2 producer, persistence, query or GUI capability is claimed. Native Windows/macOS engines and physical hardware remain unverified. |

Manifest SHA-256 `fd74bd0ef6b701fddc536e0eca1a3163fbfdb137dba9251d60880b3a38f69542`.
