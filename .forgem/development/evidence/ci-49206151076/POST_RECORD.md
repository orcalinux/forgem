# Independent validation

14 December 2026 (UTC), local Debian. Validation ran after the job logs, registry, manifest,
roadmap and handoff were final, in a clean detached worktree at `cdbce23` plus only these
evidence files. It excluded the user's local `/audit/` change, the untracked audit folder and
the in-progress M3.1 staging-ceiling edits. This receipt sits outside the manifest.

| Gate | Result |
|---|---|
| Hosted SHA-256 comparison | 395 source hashes, recomputed with `git cat-file` (CRLF read as LF), match `cdbce2355245a7a0f22ba3782bc1696caf4202c7` (tree `28e0892e396fb5193d5cddb21e89de89ca00fd1f`). All 18 artifact hashes match the files here. |
| Task registry and generated roadmap | 82 valid tasks. Roadmap current. ENG-01, USER-08, FND-03 and ENG-02 are CURRENT on this run against the worktree. |
| Registry tests | `tests/test_task_queue.py`: 24 passed. |
| Strict documentation build | Passed (`scripts/build-docs.sh`, pinned docs environment). |
| Job conclusions | All eight jobs `success` on head `cdbce23`, read from the GitHub API (`jobs.json`). |
| Matrix skip inventories | Match run `49195959181` once line numbers are removed, plus the two M3.3b additions listed in `README.md`. Real-engine skips are identical (six FreeRTOS cases). |
| Log hygiene | No tokens, credentials or local home paths in the kept logs (the only `ghp_` match is the `ghp_import` package name). |

Manifest SHA-256:
`be679e0bc75ce6caa1ee55147733ddc1a332a7263e6180b7015c2ed0984cd776`.
