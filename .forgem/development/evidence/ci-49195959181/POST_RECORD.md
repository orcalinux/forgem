# Independent validation

14 December 2026 (UTC), local Debian. Validation ran after the job logs, registry, manifest
and handoff were final. It excluded the user's local `/audit/` change, the untracked audit
folder, the in-progress M3.1 staging-ceiling edits and the uncommitted M3.3b files. This
receipt sits outside the manifest.

| Gate | Result |
|---|---|
| Hosted SHA-256 comparison | 393 source hashes, recomputed with `git cat-file` (CRLF read as LF), match `0aafbc218f19a0002f5eaa853a49f2e88382bcf5` (tree `cd5a9e3bd01ccd660de8b2d348e54791b8a82786`). All 15 artifact hashes match the files here. |
| Task registry and generated roadmap | 82 valid tasks. Roadmap current. USER-08, CORE-02, FND-07, ENG-01, ENG-02 and REN-07 are CURRENT against the working tree. |
| Registry tests | `tests/test_task_queue.py`: 24 passed. |
| Strict documentation build | Passed (`scripts/build-docs.sh`, pinned docs environment). |
| Job conclusions | All eight jobs `success` on head `0aafbc2`, read from the GitHub API (`jobs.json`). |
| Matrix skip inventories | All six match run `49182398308` once line numbers are removed. |

Manifest SHA-256:
`cfff134b30896bcb7ed6c0e3a71abaf2d97f521f8737a19bf64a735b9a2626c0`.
