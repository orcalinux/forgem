# Independent validation

13 December 2026 (UTC), local Debian and Python 3.13. Validation ran on a
`git checkout-index` export after the job logs, registry and manifests were
final. It used the committed `mkdocs.yml` and excluded the user's local
`/audit/` changes, the untracked audit folder and the in-progress source edits.
This receipt sits outside the manifests.

| Gate | Result |
|---|---|
| Hosted SHA-256 comparison | All 128 bound source hashes match the staged export and hosted revision `1b4c4113afb9be8666678c1d7626f6f814acbb01` (tree `f12400705dea6efd81e86107e66b31b138f4f6b5`). All nine hosted artifact hashes match. |
| Local SHA-256 comparison | All 128 source hashes for each local manifest match their respective tested revisions. All 17 original-run and six correction-run artifact hashes match. |
| Task registry and generated roadmap | 82 valid tasks. Roadmap current. |
| UI contracts | Passed. |
| Strict documentation build | Passed. |
| Task registry, documentation and Help tests | 40 passed in 46.34 seconds against the bundled documentation output. |
| Staged whitespace check | Passed. |

Hosted manifest SHA-256:
`9dba9530a99286733627850d405b90467e7b3b100e3ae5c6a41d3be85a0af1f6`.

The initial validation run reported 35 passed and five skipped when the
documentation was built into a different directory. The rerun built into
`documentation-site/` and exercised all 40 tests.
