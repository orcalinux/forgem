# Independent validation

11 December 2026 (US Eastern), Debian 13 and Python 3.13.5. Validation ran on
an export of the staged evidence commit after recording the hosted logs and
manifest. It used the committed `mkdocs.yml` and excluded the local `/audit/`
change and `docs/audit/`. This receipt is outside the manifest.

| Gate | Result |
|---|---|
| SHA-256 comparison | 81 bound file hashes match the staged export and the exact hosted commit `60b3d1f4228679be1e8f3620a9ca557d9a7c2e6c` (tree `9dac3b4669e3017205c3d19ba9716ecfa72e433f`). All 11 artifact hashes match. |
| Task registry and queue | 82 valid tasks, roadmap current, no open Phase 02 implementation task. |
| UI contracts and generated command reference | UI inventory complete, no unreviewed patterns, regenerated command reference identical. |
| Strict documentation build | Passed. |
| `pytest -q -rfs -p no:cacheprovider tests/test_task_queue.py tests/test_docs_site.py tests/test_docs_controls.py tests/test_commands.py tests/test_boards.py tests/test_device_support.py` | 121 collected and passed in 45.75 seconds. Zero failures or skips. |
| `git diff --cached --check` | Passed. |

Manifest SHA-256:
`4f1a50e3c8d53b71f3367bd411e4d1e23aa33e926a64b23f811a8c6886a4ee57`.
