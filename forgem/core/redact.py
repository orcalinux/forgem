"""What a session record may say about the computer it was made on (ADR 0011, privacy).

Launch metadata is an *allowlist*: only the keys in :data:`LAUNCH_KEYS` are kept, and only
as plain scalars or lists of them.  The raw argument vector and the environment are never
recorded.  Host paths are masked consistently (:func:`mask_path`): the project folder becomes
``$PROJECT``, ForgeM's tools folder ``$TOOLS``, the temporary folder ``$TMP``, the home folder
``$HOME`` and any other absolute path ``<abs-path>``.
"""

from __future__ import annotations

import os
import re
import tempfile

#: launch facts a record may hold; anything else is dropped
LAUNCH_KEYS = ("engine", "engine_version", "board", "description", "machine_flags", "network", "gdb",
               "run_limit_ms", "isolation")

#: fixed, ForgeM-generated engine flags that may be named in a record (never their values when paths)
MACHINE_FLAGS = ("-display none", "-monitor none", "-S", "-semihosting-config", "-chardev file",
                 "-chardev null", "--disable-gui", "--plain", "--port")

_SECRETISH = re.compile(r"(?i)(token|secret|passw|credential|api[_-]?key|auth)")


def _roots(project_dir: str, tools_dir: str = "") -> list[tuple[str, str]]:
    roots = [(project_dir, "$PROJECT"), (tools_dir, "$TOOLS"), (tempfile.gettempdir(), "$TMP"),
             (os.path.expanduser("~"), "$HOME")]
    found = []
    for root, label in roots:
        if root:
            for variant in {os.path.abspath(root), os.path.realpath(root)}:
                found.append((variant.rstrip("/\\") or variant, label))
    return sorted(found, key=lambda item: len(item[0]), reverse=True)


def mask_path(path: str, project_dir: str, tools_dir: str = "") -> str:
    """``path`` with its host-specific prefix replaced (forward slashes in the result)."""
    if not path:
        return path
    if not os.path.isabs(path):
        return path.replace("\\", "/")
    absolute = os.path.abspath(path)
    for root, label in _roots(project_dir, tools_dir):
        if absolute == root or absolute.startswith(root + os.sep):
            return (label + absolute[len(root):]).replace("\\", "/")
    return "<abs-path>"


def launch_metadata(facts: dict, project_dir: str, tools_dir: str = "") -> dict:
    """The allowlisted part of ``facts``; strings that look like paths are masked."""
    def clean(value):
        if isinstance(value, bool) or value is None or isinstance(value, (int, float)):
            return value
        if isinstance(value, str):
            if _SECRETISH.search(value):
                return "<redacted>"
            return mask_path(value, project_dir, tools_dir) if os.path.isabs(value) else value
        if isinstance(value, (list, tuple)):
            return [clean(item) for item in value if isinstance(item, (str, int, float, bool))]
        return None
    return {key: clean(facts[key]) for key in LAUNCH_KEYS if key in facts}


_LOG_LEVEL = re.compile(r"^(?:\d{2}:\d{2}:\d{2}(?:\.\d+)?\s+)?\[(DEBUG|INFO|WARNING|ERROR|FATAL)\]")
_SAFE_ENGINE_EVENTS = (
    (re.compile(r"Starting emulation(?:\.\.\.)?"), "Starting emulation"),
    (re.compile(r"GDB server.*started on port \d+"), "GDB server started"),
    (re.compile(r"Unhandled exception(?:[.:\s].*)?"), "Unhandled exception"),
)


def diagnostic_line(line: str) -> str:
    """Summarize one engine line without persisting its arbitrary text or arguments."""
    severity = _LOG_LEVEL.match(line)
    message = line[severity.end():].lstrip() if severity else line.strip()
    for pattern, label in _SAFE_ENGINE_EVENTS:
        if pattern.fullmatch(message):
            return label
    return f"[{severity[1]}] <redacted line>" if severity else "<redacted line>"
