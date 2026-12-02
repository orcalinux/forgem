# 0004 Workspace trust for project-supplied code

**Status:** Accepted · **Checked by:** `tests/test_trust.py`

## Context

Building and debugging a project starts GCC, the linker, OpenOCD or pyOCD. Some project
settings and files make those tools run code that the project supplies: compiler
options such as `-wrapper`, `-fplugin` and `-B`, OpenOCD scripts in the project folder,
and the `pyocd_user.py` that pyOCD runs automatically from its working directory. A
downloaded project could use any of them to run commands as the user on the first build or
download. Most projects use none of them.

## Decision

* `forgem.core.trust` (pure, no Qt) lists the *findings*: each setting or file, with why it
  runs code. Everything else in a project is treated as data.
* The GUI asks once before building, downloading, erasing, resetting, debugging or checking
  a project that has findings the user has not accepted. **Cancel** is the default button.
* Trust is stored in the user's settings as one digest per accepted finding, keyed by the
  project file's real path. A project cannot trust itself. A project is trusted while all
  of its findings were accepted, so removing or copying a setting keeps the trust and
  adding one asks again.
* A project without findings never asks. Prompting for every project would teach people to
  click through the dialog.
* The command line does not ask. Naming a project is consent, as with `make`. It prints the
  findings as a warning when the project is not trusted.
* A folder check asks once for all projects in the folder and does not store the answer.

## Consequences

* The list of findings has to keep up with the tools ForgeM starts. A new tool, or a new
  option that runs programs, needs an entry and a test.
* Trust protects the boundary from *project data* to the host. It does not sandbox the
  build or the firmware. Fingerprints cover the accepted setting and its value, including
  a separate linker path, rather than the contents of scripts at accepted paths.
* Renode's network listeners are a different boundary (SEC-02), handled outside this
  decision by running Renode in a private network namespace.

## How it is checked

`tests/test_trust.py` covers each finding kind, the flags that are not findings, the trust
rules (copy, remove, add), per-file keys and settings validation. It also checks the
GUI: declining stops the build, accepting is remembered, probe tools and debugging ask,
and a folder check asks once. It also checks the CLI warning.
Regression cases cover an execution option placed in the raw optimization field,
changing a separate linker program argument and the project check's warning.
