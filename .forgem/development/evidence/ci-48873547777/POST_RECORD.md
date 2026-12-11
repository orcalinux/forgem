# Independent validation

11 December 2026, local Linux (Debian 13, Python 3.13.5). This ran on an export of
the staged evidence commit (`git checkout-index`), after the job logs, README,
registry and `manifest.json` were final. The export excludes the user's
uncommitted `/audit/` line in `mkdocs.yml` and the untracked `docs/audit/`. This
receipt is not an input of the manifest it validates.

| Check | Result |
|---|---|
| `python3 scripts/task_queue.py check` and `next 02` | 82 valid tasks, roadmap current; CORE-02 (P1) and DEV-01 are next |
| Independent digest comparison | 64/64 source hashes match the staged tree and the committed blobs at `80557e3` (tree `05c29a1` verified); 9/9 artifact hashes match |
| `.venv/bin/python scripts/check_ui_contracts.py` | No unreviewed patterns; module inventory complete |
| `FORGEM_DOCS_ENV=<docs-env> bash scripts/build-docs.sh` | Strict build passed |
| `pytest -q -rs -p no:cacheprovider tests/test_task_queue.py tests/test_docs_site.py tests/test_docs_controls.py` | 36 collected and passed, zero failures or skips |
| `git diff --cached --check` | Passed |

Validated manifest SHA-256:
`2ee0046125b7a4a8f53ff018cd9cf2a5ef2cd913a406b21b94d8a355c2277ad2`.
