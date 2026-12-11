# Independent validation

11 December 2026, local Linux (Debian 13, Python 3.13.5). This ran on an export of
the staged evidence commit (`git checkout-index`), after the job logs, review,
registry and `manifest.json` were final. It does not cover the working tree's uncommitted CMD-01 changes. This
receipt is not an input of the manifest it validates.

| Check | Result |
|---|---|
| `python3 scripts/task_queue.py check` and `next 02` | 82 valid tasks, roadmap current; CORE-02 no longer waits on ENG-01 |
| Independent digest comparison | 58/58 source hashes match the staged tree and the committed blobs at `7945fe5` (tree `ad2bf86` verified); 10/10 artifact hashes match |
| `.venv/bin/python scripts/check_ui_contracts.py` | No unreviewed patterns; module inventory complete |
| `FORGEM_DOCS_ENV=<docs-env> bash scripts/build-docs.sh` | Strict build passed |
| `pytest -q -rs -p no:cacheprovider tests/test_task_queue.py tests/test_docs_site.py tests/test_docs_controls.py` | 36 collected and passed, zero failures or skips |
| `git diff --cached --check` | Passed |

Validated manifest SHA-256:
`cab3102500539e307124c0f1b3c0706a6cc6d53810b75412449b739422609712`.
