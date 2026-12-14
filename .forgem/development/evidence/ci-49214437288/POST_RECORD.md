# Independent validation

14 December 2026 (UTC), local Debian. The evidence was checked in the detached
verification worktree, with no in-progress application or audit changes.

| Gate | Result |
|---|---|
| Source identity | All 396 source digests agree with Git blobs from `526cbe38148053e57ff8713696c76210467b6ed2`, tree `bb13ed2814e647d968d2f3e1eb1fa5c68663204a`, after CRLF normalization. |
| Evidence integrity | All nine artifact digests agree with the retained logs and GitHub job metadata. Runner home prefixes were masked before hashing. The earlier failed run remains in its original evidence directory. |
| Hosted identity | GitHub reported terminal success for all eight saved job IDs on the exact source revision. |
| Registry and docs | 82 valid tasks, generated roadmap current, 24 registry tests passed and strict documentation build passed. Bound sources and tests for ENG-01, FND-03, ENG-02, USER-08 and DEV-01 match the tested revision. |
| Skip inventory | Six FreeRTOS engine cases remain skipped. Each Windows job added seven fail-closed recording skips and one POSIX named-pipe skip. |

Manifest SHA-256 `832c88702d8aa5fb108805b94db34333612372de67c9b4a1a3c98ba2b1f7d168`.
