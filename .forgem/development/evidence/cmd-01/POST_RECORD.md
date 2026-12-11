# Independent validation

11 December 2026, local Linux. Ran on an export of the staged CMD-01 commit (`git checkout-index`) after the logs, registry, roadmap and `manifest.json` were final. This receipt is not an input of the manifest it validates.

```
## task_queue
82 tasks valid; roadmap current
P1 DISCOVERED   CORE-02  Shared project/workspace and session-artifact services [waiting: ENG-01]
P2 IMPLEMENTED  CMD-01   Unified command registry shared by GUI, palette and CLI (doctor, tools, devices)
P2 DISCOVERED   DEV-01   Device database and board packages with capability levels
## manifest
9/9 source hashes and 16/16 artifact hashes match the staged tree
## generated reference
reference-unchanged
## ui contracts
UI contracts: no unreviewed patterns; module inventory is complete.
## docs
INFO    -  Documentation built in 1.27 seconds
## pytest
..........................................................               [100%]
58 passed in 45.87s
## diff check
passed
```

Commands: `task_queue.py check` and `next 02`; independent digest comparison; `scripts/gen_commands_doc.py` regenerated in the export and compared; `scripts/check_ui_contracts.py`; `scripts/build-docs.sh` (strict); `pytest -q -rs -p no:cacheprovider tests/test_task_queue.py tests/test_commands.py tests/test_docs_site.py tests/test_docs_controls.py`; `git diff --cached --check`.

Validated manifest SHA-256:
`c499d7dcb1a3eb08b78d21d45efd6480e69b06f9bcdd135074ccd32494306683`.
