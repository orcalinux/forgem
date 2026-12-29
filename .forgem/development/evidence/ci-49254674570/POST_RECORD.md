# Independent validation of the M3.6 final-acceptance record run

29 December 2026 (UTC). Validation ran against the exact commit and the live GitHub API. The
owner's audit files were outside the review.

| Gate | Result |
|---|---|
| Hosted identity | The GitHub API independently confirmed both attempts on `40b213a22b05e11e2e2ed7ad97e61d90a87b6543`. Attempt 1 concluded `failure`, and its only unsuccessful job was `151533205801` (macOS Python 3.10), cancelled with no runner. Attempt 2 concluded `success`, and all eight job IDs match `jobs.json`. |
| Source identity | All 407 source digests match the Git blobs at tree `5c218f98e3cf7c86b8d50c10cfaf74c3464da934` after CRLF normalization. |
| Evidence integrity | All twelve hashed transcripts and metadata files match their recorded digests. For every job, the individual skip entries add up to the summary's skip count. Raw runner logs and the full API answers, which name the actor, the commit author and the runners, stayed local; only sanitized pytest results and job metadata are kept here. A scan found no home directory, account name, token or secret in the retained files. |
| Registry and docs | 82 valid tasks and a current generated roadmap. UI contracts, the strict MkDocs build and the focused registry and docs tests passed on the exported record tree. |
| Acceptance | Evidence only. The counts equal run `49251023736`, which remains the acceptance run for VS-01 and ADR 0011. The cancelled attempt is a failure and is not counted. Native Windows and macOS engines and physical hardware remain unverified. |

Manifest SHA-256 `ace6804792ab7154e520d146565f61319d3fc81461fc09b7b1efdd3e1d253a98`.
