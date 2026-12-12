"""Board packages: named boards on top of the device database (DEV-01).

A board is a microcontroller plus the way it is wired for debugging: the debug probe tool,
the OpenOCD interface and target scripts, the pyOCD target, the probe clock and the
simulated board.  ForgeM's own boards are not invented here; boards come from **board
packages**, JSON files the user installs into ``<config>/boards/``::

    {"schema": 1, "name": "acme-boards",
     "boards": [{"name": "Acme F4 Dev", "device": "STM32F407VG", "probe": "openocd",
                 "interface_cfg": "interface/stlink.cfg", "target_cfg": "target/stm32f4x.cfg"}],
     "devices": [ ... optional custom microcontrollers, same fields as forgem.core.devices ... ]}

Rules:

* **Data only.**  A package names OpenOCD scripts from OpenOCD's own search path
  (``interface/...``, ``target/...``, ``board/...``); absolute paths, ``..`` and extra tool
  arguments are refused, so installing a package cannot make a tool run a file the package
  supplies.  Nothing in a package is executed.
* **No silent changes.**  A package cannot redefine a device ForgeM already knows (built-in
  or from a CMSIS pack).  Duplicate boards and devices keep the first one (by file name)
  and say so.  Every dropped entry is reported as a :class:`Diagnostic`.
* **Checked before install.**  :func:`install_package` refuses a package with errors and
  writes the copy atomically below the configuration folder.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from forgem.core.devices import BUILTIN_DEVICES, GCC_CPUS, Device, core_to_gcc_cpu, load_user_devices
from forgem.core.settings import config_dir
from forgem.core.workspace import Diagnostic, write_json_atomic

BOARD_SCHEMA = 1
PROBES = ("openocd", "pyocd", "simulator")
#: Largest package file read (a package is a short list of boards).
MAX_PACKAGE_BYTES = 1024 * 1024

_SCRIPT = re.compile(r"(interface|target|board)(/[A-Za-z0-9_.+-]+)+\.cfg")
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,63}")
_NAME = re.compile(r"[^\x00-\x1f]{1,80}")
_REGION = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")


class BoardError(Exception):
    """A board package cannot be read or installed (the message says why)."""


@dataclass(frozen=True)
class Board:
    name: str
    device: str
    vendor: str = ""
    description: str = ""
    #: ``"openocd"``, ``"pyocd"``, ``"simulator"`` or ``""`` (keep the New Project choice).
    probe: str = ""
    interface_cfg: str = ""
    target_cfg: str = ""
    pyocd_target: str = ""
    adapter_speed_khz: int = 0
    #: Simulated board ("" = automatic), e.g. ``renode:stm32f4`` or ``netduinoplus2``.
    sim_machine: str = ""
    notes: str = ""
    #: Name of the package it came from.
    package: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class BoardPackage:
    name: str
    path: str
    boards: list[Board] = field(default_factory=list)
    devices: list[Device] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return not any(note.level == "error" for note in self.diagnostics)


_BOARD_FIELDS = {f.name for f in fields(Board)} - {"package"}
_TEXT_FIELDS = ("vendor", "description", "notes")


def _sim_machines() -> set[str]:
    from forgem.core.simulator import MACHINES, RENODE_PLATFORMS
    return {machine.name for machine in MACHINES} | {platform.name for platform in RENODE_PLATFORMS}


def _script_name(value: object) -> bool:
    return isinstance(value, str) and (value == "" or (
        _SCRIPT.fullmatch(value) is not None and ".." not in value.split("/")
    ))


def _parse_board(item, package: str, notes: list[Diagnostic]) -> Board | None:
    if not isinstance(item, dict):
        notes.append(Diagnostic("error", package, "a board entry is not an object"))
        return None
    name = item.get("name")
    if not isinstance(name, str) or not _NAME.fullmatch(name.strip()):
        notes.append(Diagnostic("error", package, f"a board has no usable name ({name!r})"))
        return None
    name = name.strip()
    subject = f"{package}: {name}"
    problems = []
    unknown = sorted(set(item) - _BOARD_FIELDS)
    if unknown:
        notes.append(Diagnostic("warning", subject, "ignored unknown field(s): " + ", ".join(unknown)))
    device = item.get("device")
    if not isinstance(device, str) or not device.strip():
        problems.append("it names no device")
    for key in _TEXT_FIELDS:
        if not isinstance(item.get(key, ""), str):
            problems.append(f"{key} is not text")
    probe = item.get("probe", "")
    if probe not in ("", *PROBES):
        problems.append(f"probe {probe!r} is not one of {', '.join(PROBES)}")
    for key in ("interface_cfg", "target_cfg"):
        value = item.get(key, "")
        if not _script_name(value):
            problems.append(f"{key} {value!r} is not an OpenOCD search-path script such as interface/stlink.cfg")
    pyocd = item.get("pyocd_target", "")
    if not isinstance(pyocd, str) or (pyocd and not _TOKEN.fullmatch(pyocd)):
        problems.append(f"pyocd_target {pyocd!r} is not a pyOCD target name")
    speed = item.get("adapter_speed_khz", 0)
    if not isinstance(speed, int) or isinstance(speed, bool) or not 0 <= speed <= 100_000:
        problems.append(f"adapter_speed_khz {speed!r} is not a whole number of kHz from 0 to 100000")
    machine = item.get("sim_machine", "")
    if not isinstance(machine, str) or (machine and machine not in _sim_machines()):
        problems.append(f"sim_machine {machine!r} is not a simulated board ForgeM knows")
    if problems:
        notes.append(Diagnostic("error", subject, "board not usable: " + "; ".join(problems)))
        return None
    return Board(name=name, device=device.strip(), vendor=item.get("vendor", ""),
                 description=item.get("description", ""), probe=probe, interface_cfg=item.get("interface_cfg", ""),
                 target_cfg=item.get("target_cfg", ""), pyocd_target=pyocd, adapter_speed_khz=speed,
                 sim_machine=machine, notes=item.get("notes", ""), package=package)


def _parse_device(item, package: str, notes: list[Diagnostic]) -> Device | None:
    name = item.get("name") if isinstance(item, dict) else None
    subject = f"{package}: device {name}" if isinstance(name, str) else package
    try:
        if not isinstance(name, str) or not _TOKEN.fullmatch(name):
            raise ValueError(f"the device name {name!r} is not a plain part number")
        device = Device.from_dict({**item, "pack": f"board package {package}", "svd_path": ""})
        if not all(isinstance(value, str) for value in (device.vendor, device.notes)):
            raise ValueError("vendor and notes must be text")
        if not _script_name(device.openocd_target):
            raise ValueError("openocd_target must name an OpenOCD search-path script")
        if not isinstance(device.pyocd_target, str) or (
                device.pyocd_target and not _TOKEN.fullmatch(device.pyocd_target)):
            raise ValueError("pyocd_target must be a plain pyOCD target name")
        for key, maximum in (("irq_count", 496), ("clock_hz", 1 << 32)):
            value = getattr(device, key)
            if type(value) is not int or not 0 <= value <= maximum:
                raise ValueError(f"{key} must be a whole number from 0 to {maximum}")
        for region in (device.flash, device.ram, *device.extra_ram):
            if not all(isinstance(v, int) and not isinstance(v, bool) for v in (region.start, region.size)) \
                    or region.start < 0 or region.size <= 0 or region.start + region.size > 1 << 32:
                raise ValueError(f"memory region {region.name} is not inside the 32-bit address space")
            if not isinstance(region.name, str) or not _REGION.fullmatch(region.name):
                raise ValueError("memory region name must be a linker identifier")
            if not isinstance(region.access, str) or not re.fullmatch(r"[rwx]{1,3}", region.access):
                raise ValueError("memory region access must use r, w or x")
        names = {"FLASH", "RAM"}
        for region in device.extra_ram:
            if region.name in names:
                raise ValueError(f"duplicate memory region {region.name}")
            names.add(region.name)
        if not isinstance(device.core, str) or not device.core.strip() or \
                core_to_gcc_cpu(device.core) not in GCC_CPUS:
            raise ValueError(f"core {device.core!r} is not a Cortex-M core GCC builds for")
        if device.fpu not in ("none", "sp", "dp"):
            raise ValueError(f"fpu {device.fpu!r} is not none, sp or dp")
    except (TypeError, KeyError, ValueError, AttributeError) as exc:
        notes.append(Diagnostic("error", subject, f"device not usable: {exc}"))
        return None
    return device


def parse_package(data, origin: str) -> BoardPackage:
    """Check a package's structure.  Device references are checked by :func:`check_references`."""
    stem = Path(origin).stem
    package = BoardPackage(stem, origin)
    notes = package.diagnostics
    if not isinstance(data, dict):
        notes.append(Diagnostic("error", stem, "a board package is a JSON object"))
        return package
    schema = data.get("schema")
    if type(schema) is not int or schema != BOARD_SCHEMA:
        notes.append(Diagnostic("error", stem, f"schema {schema!r} is not {BOARD_SCHEMA}; this ForgeM reads "
                                f"board package schema {BOARD_SCHEMA}"))
        return package
    name = data.get("name", stem)
    if not isinstance(name, str):
        notes.append(Diagnostic("error", stem, "the package name is not text"))
        return package
    try:
        from forgem.core.paths import portable_component
        package.name = portable_component(name.strip())
    except ValueError:
        notes.append(Diagnostic("error", stem, f"the package name {name!r} cannot be a file name"))
        return package
    unknown = sorted(set(data) - {"schema", "name", "boards", "devices", "description"})
    if unknown:
        notes.append(Diagnostic("warning", package.name, "ignored unknown field(s): " + ", ".join(unknown)))
    boards, devices = data.get("boards", []), data.get("devices", [])
    if not isinstance(boards, list) or not isinstance(devices, list):
        notes.append(Diagnostic("error", package.name, "boards and devices must be lists"))
        return package
    if not boards and not devices:
        notes.append(Diagnostic("error", package.name, "the package has no boards and no devices"))
    for item in devices:
        device = _parse_device(item, package.name, notes)
        if device and any(d.name.lower() == device.name.lower() for d in package.devices):
            notes.append(Diagnostic("error", package.name, f"device {device.name} is defined twice"))
        elif device:
            package.devices.append(device)
    for item in boards:
        board = _parse_board(item, package.name, notes)
        if board and any(b.name.lower() == board.name.lower() for b in package.boards):
            notes.append(Diagnostic("error", package.name, f"board {board.name} is defined twice"))
        elif board:
            package.boards.append(board)
    return package


def _load(path: str) -> tuple[object, BoardPackage]:
    """Read ``path`` once (at most ``MAX_PACKAGE_BYTES``) and check it; returns the data and the package."""
    stem = Path(path).stem
    try:
        with open(path, "rb") as stream:
            raw = stream.read(MAX_PACKAGE_BYTES + 1)
        if len(raw) > MAX_PACKAGE_BYTES:
            return None, BoardPackage(stem, path, diagnostics=[Diagnostic(
                "error", stem, f"the file is larger than {MAX_PACKAGE_BYTES // 1024} KiB")])
        data = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return None, BoardPackage(stem, path, diagnostics=[Diagnostic("error", stem, f"cannot be read: {exc}")])
    return data, parse_package(data, path)


def read_package(path: str) -> BoardPackage:
    """Read and check one package file; problems are diagnostics, never exceptions."""
    return _load(path)[1]


def boards_dir() -> str:
    return os.path.join(config_dir(), "boards")


def _installed_files() -> list[str]:
    folder = boards_dir()
    try:
        names = sorted(os.listdir(folder))
    except FileNotFoundError:
        return []
    return [os.path.join(folder, name) for name in names if name.endswith(".json")
            and os.path.isfile(os.path.join(folder, name)) and not os.path.islink(os.path.join(folder, name))]


def _known_devices() -> dict[str, str]:
    """Device name (lower case) -> where ForgeM already knows it from."""
    known = {name.lower(): "built-in" for name in BUILTIN_DEVICES}
    for name, device in load_user_devices().items():
        known.setdefault(name.lower(), f"pack {device.pack}" if device.pack else "a device file")
    return known


@dataclass
class Catalog:
    """Every installed package, the boards and custom devices kept, and what was dropped."""

    packages: list[BoardPackage]
    boards: dict[str, Board]
    devices: dict[str, Device]
    diagnostics: list[Diagnostic]


def catalog(extra: BoardPackage | None = None) -> Catalog:
    """Merge the installed packages (and ``extra``, checked as if installed) in file-name order."""
    packages = [read_package(path) for path in _installed_files()]
    if extra is not None:
        packages = [p for p in packages if p.name != extra.name] + [extra]
    known = _known_devices()
    devices: dict[str, Device] = {}
    owners: dict[str, str] = {}
    boards: dict[str, Board] = {}
    notes: list[Diagnostic] = []
    for package in packages:
        notes.extend(package.diagnostics)
        for device in package.devices:
            key = device.name.lower()
            if key in known:
                notes.append(Diagnostic("warning", f"{package.name}: device {device.name}",
                                        f"ignored: ForgeM already knows {device.name} ({known[key]}); a board "
                                        "package cannot change a known device"))
            elif key in devices:
                notes.append(Diagnostic("warning", f"{package.name}: device {device.name}",
                                        f"ignored: already defined by board package {owners[key]}"))
            else:
                devices[key] = device
                owners[key] = package.name
    for package in packages:
        for board in package.boards:
            key = board.name.lower()
            target = board.device.lower()
            if target not in known and target not in devices:
                package.diagnostics.append(Diagnostic("error", f"{package.name}: {board.name}",
                                                      f"board not usable: device {board.device} is not known"))
                notes.append(package.diagnostics[-1])
            elif key in boards:
                notes.append(Diagnostic("warning", f"{package.name}: {board.name}",
                                        f"ignored: board package {boards[key].package} already defines it"))
            else:
                boards[key] = board
    return Catalog(packages, {b.name: b for b in sorted(boards.values(), key=lambda b: b.name.lower())},
                   {d.name: d for d in devices.values()}, notes)


def package_devices() -> dict[str, Device]:
    """Custom devices from installed board packages (never a device ForgeM already knows)."""
    return catalog().devices


def get_board(name: str) -> Board | None:
    boards = catalog().boards
    return boards.get(name) or next((b for key, b in boards.items() if key.lower() == (name or "").lower()), None)


def install_package(path: str) -> tuple[str, BoardPackage]:
    """Check ``path`` against the installed packages and copy it into the boards folder.

    Raises :class:`BoardError` when the package has errors; installing a package with the same
    name replaces it."""
    from forgem.core.paths import confined_path

    data, package = _load(path)
    if package.valid:
        package = next(p for p in catalog(package).packages if p is package)
    if not package.valid:
        raise BoardError("; ".join(f"{note.subject}: {note.message}" for note in package.diagnostics
                                   if note.level == "error"))
    root = Path(config_dir())
    root.mkdir(parents=True, exist_ok=True)
    try:
        folder = confined_path(root, root / "boards")
        folder.mkdir(exist_ok=True)
        destination = confined_path(root, folder / f"{package.name}.json")
        if destination.exists() and not destination.is_file():
            raise BoardError(f"{destination} is not a file")
        write_json_atomic(destination, data)
    except (OSError, ValueError) as exc:
        raise BoardError(f"board package not installed: {exc}") from exc
    package.path = str(destination)
    return str(destination), package


def apply_board(target, board: Board) -> None:
    """Set a project target's device-independent debug settings from ``board``."""
    debug = target.debug
    if board.probe:
        debug.probe = board.probe
    if board.interface_cfg:
        debug.interface_cfg = board.interface_cfg
    if board.target_cfg:
        debug.target_cfg = board.target_cfg
    if board.pyocd_target:
        debug.pyocd_target = board.pyocd_target
    if board.adapter_speed_khz:
        debug.adapter_speed_khz = board.adapter_speed_khz
    if board.sim_machine:
        debug.sim_machine = board.sim_machine
