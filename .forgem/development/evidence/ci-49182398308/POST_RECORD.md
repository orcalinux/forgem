# Independent validation

13 December 2026 (UTC), local Debian and Python 3.13. Validation ran against
the committed revision `4bfd6dc7e171c9d3367fedb560db201688616328` after the job
logs, registry and manifests were final. It excluded the user's local `/audit/`
changes, the untracked audit folder and the in-progress M3.1 source edits.
This receipt sits outside the manifests.

| Gate | Result |
|---|---|
| Hosted SHA-256 comparison | 393 committed-blob source hashes match `4bfd6dc7e171c9d3367fedb560db201688616328` (tree `16e01df842f5fbf1c83f9231db903f867aea86cb`). All eight hosted artifact hashes match. |
| Local SHA-256 comparison | 13 working-tree source hashes and 11 local artifact hashes in `m3-2/manifest.json` match the tested revision. |
| Task registry and generated roadmap | 82 valid tasks. Roadmap current. |
| Strict documentation build | Passed. |
| UI contracts | Passed. |
| Focused async/UI suite | 202 passed in 34.82s. |
| Local full suite | 1,566 passed, 1 skipped (native Windows Job Objects) in 12:51. |
| Real Renode/QEMU GUI debug | 2 passed in 8.95s. |
| Render stability | 1,226 dark frames, 1,225 light frames, zero failures. |

Hosted manifest SHA-256:
`f9fd4f34805b36ea5a7e774cd0fef34649a8ac088dbbc0bd1fe3ed5fbb4b0271`.
