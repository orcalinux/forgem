"""Owned configuration and native capture for recorded Renode runs."""

from __future__ import annotations

import configparser
import hashlib
import os
import re
import stat
import sys
from dataclasses import dataclass, field
from pathlib import Path

from forgem.core.fsafe import O_BINARY
from forgem.debug.renode_monitor import MonitorError, RenodeMonitor

CONFIG_LIMIT = 64 * 1024
TRACE_HEADER = b"ReTrace\x05"
TRACE_FORMAT = "PCAndOpcode"
PERIPHERAL_LIMIT = 32
LOG_LINE_LIMIT = 16 * 1024
_PERIPHERAL = re.compile(r"(?:sysbus\.)?([a-zA-Z_][a-zA-Z0-9_]{0,63})")
_KEY = re.compile(r"[a-zA-Z0-9_.-]{1,80}")
_PROMPT = re.compile(r"\s*\([\w-]+\)\s*")
_BOOLEAN = frozenset({"true", "false"})
_TIMESTAMPS = frozenset({"Host", "Virtual", "Both"})
_PRESERVED = {
    "always-log-machine-name": _BOOLEAN,
    "collapse-repeated-log-entries": _BOOLEAN,
    "log-timestamps-type": _TIMESTAMPS,
    "terminal": frozenset({"Termsharp", "Console"}),
    "use-synchronous-logging": _BOOLEAN,
}


class RenodeCaptureError(Exception):
    """A recorded-run setting or capture command could not be applied safely."""


def _config_source(executable: str, explicit: str, work: Path) -> tuple[str, bytes]:
    home = Path.home()
    xdg = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    user = home / "Library" / "Application Support" if sys.platform == "darwin" else (
        xdg if xdg.is_absolute() else home / ".config")
    candidates = [("explicit", work / explicit)] if explicit else [
        ("installation", Path(executable).resolve().parent / "renode.config"),
        ("user", user / "renode" / "config"),
    ]
    for kind, path in candidates:
        try:
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | O_BINARY)
            with os.fdopen(fd, "rb") as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    raise RenodeCaptureError(f"Renode's {kind} configuration is not a regular file")
                source = stream.read(CONFIG_LIMIT + 1)
        except FileNotFoundError:
            if kind == "explicit":
                raise RenodeCaptureError("Renode's explicit configuration file is missing") from None
            continue
        except OSError:
            raise RenodeCaptureError(f"Renode's {kind} configuration could not be read") from None
        if len(source) > CONFIG_LIMIT:
            raise RenodeCaptureError(f"Renode's {kind} configuration exceeds {CONFIG_LIMIT // 1024} KiB")
        return kind, source
    return "defaults", b""


def prepare_config(plan, peripheral: bool) -> tuple[dict, str]:
    """Insert an owned configuration, including the user settings known to be safe."""
    command_start = plan.argv.index("--") + 1 if plan.private_ports else 0
    engine, *args = plan.argv[command_start:]
    explicit = ""
    for index, option in enumerate(args):
        if option == "--config" and index + 1 < len(args):
            explicit = args[index + 1]
            del args[index:index + 2]
            break
        if option.startswith("--config="):
            explicit = option.partition("=")[2]
            del args[index]
            break
    work = Path(plan.workdir)
    if any(not ch.isprintable() for ch in str(work)):
        raise RenodeCaptureError("The Renode configuration work path contains control characters.")
    source_kind, source = _config_source(engine, explicit, work)
    user = configparser.ConfigParser(interpolation=None, delimiters=("=",), default_section="\0")
    user.optionxform = str
    try:
        user.read_string(source.decode("utf-8-sig"))
    except (configparser.Error, UnicodeError):
        raise RenodeCaptureError("Renode's configuration could not be parsed safely. Review it before "
                                 "recording, or run without recording.") from None
    overrides = {"history-path": str(work / "monitor.history")}
    if peripheral:
        overrides.update({"log-timestamps-type": "Both", "use-synchronous-logging": "true",
                          "collapse-repeated-log-entries": "false", "always-log-machine-name": "false"})
    kept, changed, dropped = {}, [], []
    for section in user.sections():
        for key, value in user.items(section):
            label = f"{section}.{key}" if _KEY.fullmatch(section) and _KEY.fullmatch(key) else "(nonstandard key)"
            if section == "general" and key in overrides:
                changed.append(label)
            elif section == "general" and value in _PRESERVED.get(key, ()):
                kept[key] = value
            else:
                dropped.append(label)
    owned = work / "recorded-renode.config"
    try:
        fd = os.open(owned, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write("[general]\n")
            for key, value in {**kept, **overrides}.items():
                stream.write(f"{key}={value}\n")
    except OSError:
        raise RenodeCaptureError("ForgeM could not write the owned Renode configuration") from None
    plan.argv[command_start:] = [engine, "--config", str(owned), *args]
    plan.env = {**plan.env, "STARTUP_COMMAND": ""}
    if os.environ.get("STARTUP_COMMAND"):
        changed.append("environment.STARTUP_COMMAND")
    notice = f"Renode will use a ForgeM-owned configuration (source: {source_kind})."
    if changed:
        notice += " Overridden: " + ", ".join(sorted(set(changed))) + "."
    if dropped:
        notice += " Omitted: " + ", ".join(sorted(set(dropped))) + "."
    known_labels = {f"general.{key}" for key in _PRESERVED.keys() | overrides.keys()}
    provenance = {"source_kind": source_kind,
                  "user_file_sha256": hashlib.sha256(source).hexdigest() if source_kind != "defaults" else None,
                  "keys_used": sorted(f"general.{key}" for key in kept),
                  "keys_overridden": sorted(set(changed)),
                  "keys_dropped": sorted(set(dropped) & known_labels),
                  "other_dropped_key_count": len(set(dropped) - known_labels)}
    return provenance, notice


def peripheral_names(names: list[str]) -> tuple[str, ...]:
    """Accept named sysbus peripherals only. Names cannot contain Monitor syntax."""
    matches = [_PERIPHERAL.fullmatch(name) for name in names[:PERIPHERAL_LIMIT]]
    if len(names) > PERIPHERAL_LIMIT or not all(matches):
        raise RenodeCaptureError(f"Choose at most {PERIPHERAL_LIMIT} named sysbus peripherals.")
    return tuple(dict.fromkeys(match[1] for match in matches))


def _quoted_path(path: str) -> str:
    if not path.isascii() or any(ch in path for ch in '"\\\r\n') or any(ord(ch) < 32 for ch in path):
        raise RenodeCaptureError("The Renode capture work path contains unsupported characters.")
    return f'"{path}"'


def _execute(monitor: RenodeMonitor, command: str, action: str, acknowledgement: str = "") -> None:
    try:
        answer = monitor.execute(command)
    except MonitorError:
        raise RenodeCaptureError(f"Renode Monitor did not confirm {action}.") from None
    lines = [line.strip() for line in answer.splitlines() if line.strip()]
    if acknowledgement and lines[:1] != [acknowledgement]:
        raise RenodeCaptureError(f"Renode Monitor did not confirm {action}.")
    prompt = lines[1:] if acknowledgement else lines
    if len(prompt) != 1 or not _PROMPT.fullmatch(prompt[0]):
        raise RenodeCaptureError(f"Renode Monitor refused {action}.")


@dataclass
class NativeCapture:
    """Control the native outputs while the existing simulator owns Renode."""

    port: int
    trace: str = ""
    log: str = ""
    peripherals: tuple[str, ...] = ()
    _monitor: RenodeMonitor | None = field(default=None, init=False)

    def start(self) -> None:
        if not (self.trace or self.log):
            return
        try:
            monitor = self._monitor = RenodeMonitor(self.port)
        except MonitorError:
            raise RenodeCaptureError("The Renode Monitor could not be opened for recording.") from None
        try:
            if self.log:
                _execute(monitor, f"logFile {_quoted_path(self.log)} true", "opening the peripheral log")
                for name in self.peripherals:
                    _execute(monitor, f"sysbus LogPeripheralAccess sysbus.{name} true",
                             f"enabling access logging for {name}")
            if self.trace:
                _execute(monitor, f'cpu CreateExecutionTracing "forgemTrace" {_quoted_path(self.trace)} '
                         f'{TRACE_FORMAT} true false true', "starting execution tracing")
        except RenodeCaptureError:
            self.close()
            raise

    def flush(self) -> set[str]:
        monitor = self._monitor
        if monitor is None:
            return set()
        flushed = set()
        try:
            _execute(monitor, "pause", "pausing simulation", "Pausing emulation...")
            if self.trace:
                _execute(monitor, "cpu DisableExecutionTracing", "flushing the execution trace")
                flushed.add("execution-trace")
            if self.log:
                for name in self.peripherals:
                    _execute(monitor, f"sysbus LogPeripheralAccess sysbus.{name} false",
                             f"stopping access logging for {name}")
                flushed.add("peripheral-log")
        except RenodeCaptureError:
            return flushed
        return flushed

    def close(self) -> None:
        if self._monitor is not None:
            self._monitor.close()
            self._monitor = None


def peripheral_line_pattern(names: tuple[str, ...]) -> re.Pattern[bytes]:
    """Only bus-access observations of requested peripherals leave the engine work folder."""
    names_rx = b"|".join(re.escape(name.encode("ascii")) for name in names)
    return re.compile(rb"^\[host: \d\d:\d\d:\d\d\.\d{4} \| virt: [^\]\r\n]+\]\s+\[INFO\] (?:"
                      + names_rx + rb"): \[[^\]\r\n]+\] (?:Read|Write)\w+ (?:from|to) ")
