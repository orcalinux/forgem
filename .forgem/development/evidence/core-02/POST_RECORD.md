# Independent validation

11 December 2026, local Linux. Ran on an export of the staged CORE-02 commit (`git checkout-index`) after the logs, registry, roadmap and `manifest.json` were final. This receipt is not an input of the manifest it validates.

```
## task_queue
82 tasks valid; roadmap current
P1 IMPLEMENTED  CORE-02  Shared project/workspace and session-artifact services [waiting: ENG-01]
P2 DISCOVERED   DEV-01   Device database and board packages with capability levels
## manifest
13/13 source hashes and 13/13 artifact hashes match the staged tree
## staged tree
no /audit/ exclude line in mkdocs.yml; no docs/audit/
## generated reference
reference-unchanged
## ui contracts
UI contracts: no unreviewed patterns; module inventory is complete.
## docs
INFO    -  Documentation built in 1.29 seconds
## pytest
.......................................................                  [100%]
127 passed in 64.09s (0:01:04)
## diff check
passed
```

Commands: `task_queue.py check` and `next 02`; independent digest comparison; `scripts/gen_commands_doc.py` regenerated in the export and compared; `scripts/check_ui_contracts.py`; `scripts/build-docs.sh` (strict); `pytest -q -rfs -p no:cacheprovider tests/test_task_queue.py tests/test_docs_controls.py tests/test_docs_site.py tests/test_commands.py tests/test_workspace.py tests/test_workspace_ui.py tests/test_tool_manager.py tests/test_architecture.py`; `git diff --cached --check`.

`[waiting: ENG-01]` means ENG-01's binding is STALE until the CORE-02 hosted run, not that ENG-01 is open.

Validated manifest SHA-256:
`274d6b1be76b2c0a459a7b90932b2df9c22c4533d4154bb629db80285994d01d`.
