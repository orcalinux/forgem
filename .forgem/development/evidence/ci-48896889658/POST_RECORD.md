# Independent validation

11 December 2026, local Linux (Debian 13, Python 3.13.5). This ran on an export of
the staged evidence commit (`git checkout-index`), after the job logs, README,
registry and `manifest.json` were final. The export excludes the user's
uncommitted `/audit/` line in `mkdocs.yml`, the untracked `docs/audit/` and the
uncommitted DEV-01 working-tree changes. This receipt is not an input of the
manifest it validates.

| Check | Result |
|---|---|
| `python3 scripts/task_queue.py check` and `next 02` | 82 valid tasks, roadmap current; DEV-01 is next |
| Independent digest comparison | 70/70 source hashes match the staged tree and the committed blobs at `b89b7b2` (tree `729a6cf` verified); 9/9 artifact hashes match |
| `.venv/bin/python scripts/check_ui_contracts.py` | No unreviewed patterns; module inventory complete |
| `FORGEM_DOCS_ENV=<docs-env> bash scripts/build-docs.sh` | Strict build passed |
| `pytest -q -rs -p no:cacheprovider tests/test_task_queue.py tests/test_docs_site.py tests/test_docs_controls.py` | 36 collected and passed, zero failures or skips |
| `git diff --cached --check` | Passed |

Validated manifest SHA-256:
`38553b8685018ca7b55ef5334efcf286006e4833fdfeccc2b9e4fdb3b598fcae`.
