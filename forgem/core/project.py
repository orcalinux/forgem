"""The ForgeM project format (``*.forgem``).

A project file is plain, human-editable JSON.  Example (abbreviated)::

    {
      "forgem_format": 1,
      "name": "blinky",
      "active_target": "Debug",
      "groups": [
        {"name": "Startup", "files": ["startup/startup_stm32f103c8.c"]},
        {"name": "Source",  "files": ["src/main.c"]}
      ],
      "targets": [
        {
          "name": "Debug",
          "device": "STM32F103C8",
          "cpu": "cortex-m3",
          "optimization": "-Og",
          "defines": ["STM32F103xB"],
          "include_paths": ["inc"],
          "linker_script": "ld/stm32f103c8.ld",
          "debug": {"probe": "openocd", "interface_cfg": "interface/stlink.cfg", ...}
        }
      ]
    }

All paths inside the file are stored *relative to the project file's folder*
with forward slashes, so a project can be moved or committed to git.  Use
:meth:`Project.abspath` / :meth:`Project.relpath` to convert.

The data model is a few small dataclasses.  ``to_dict``/``from_dict`` do the
(de)serialisation; unknown keys are ignored and missing keys get defaults, so
older and newer files load gracefully.
"""

from __future__ import annotations

import copy
import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

#: Bump this when the file layout changes in an incompatible way.
FORMAT_VERSION = 1
#: File extension of ForgeM projects.
PROJECT_EXTENSION = ".forgem"

#: File extensions ForgeM knows how to compile, by kind.
C_EXTENSIONS = {".c"}
CXX_EXTENSIONS = {".cpp", ".cc", ".cxx", ".c++"}
ASM_EXTENSIONS = {".s", ".S", ".asm"}
HEADER_EXTENSIONS = {".h", ".hpp", ".hh", ".hxx", ".inc"}
OBJECT_EXTENSIONS = {".o", ".obj"}
LIBRARY_EXTENSIONS = {".a"}


class ProjectError(Exception):
    """Raised when a project file cannot be read or is invalid."""


def file_kind(path: str) -> str:
    """Classify a source file by extension.

    Returns one of ``"c"``, ``"cxx"``, ``"asm"``, ``"header"``, ``"object"``,
    ``"library"`` or ``"other"``.  Note the case-sensitivity of ``.S`` vs ``.s``
    only matters for how the assembler is run (see ``builder``).
    """
    ext = os.path.splitext(path)[1]
    low = ext.lower()
    if low in C_EXTENSIONS:
        return "c"
    if low in CXX_EXTENSIONS:
        return "cxx"
    if ext in ASM_EXTENSIONS or low in {".s", ".asm"}:
        return "asm"
    if low in HEADER_EXTENSIONS:
        return "header"
    if low in OBJECT_EXTENSIONS:
        return "object"
    if low in LIBRARY_EXTENSIONS:
        return "library"
    return "other"


def _filter_known(cls, data: dict) -> dict:
    """Keep only keys that are fields of dataclass ``cls``."""
    names = {f.name for f in fields(cls)}
    return {k: v for k, v in data.items() if k in names}


@dataclass
class DebugSettings:
    """How to talk to the debug probe for flashing and debugging."""

    #: ``"openocd"``, ``"pyocd"`` or ``"simulator"`` (Renode/QEMU: no board needed).
    probe: str = "openocd"
    #: Simulated board for the simulator ("" = automatic; e.g. "renode:stm32f103", "netduino2").
    sim_machine: str = ""
    #: OpenOCD interface script, e.g. ``interface/stlink.cfg``.
    interface_cfg: str = "interface/stlink.cfg"
    #: OpenOCD target script, e.g. ``target/stm32f1x.cfg``.
    target_cfg: str = "target/stm32f1x.cfg"
    #: pyOCD target type name, e.g. ``stm32f103c8``.
    pyocd_target: str = ""
    #: Probe clock in kHz (0 = tool default).
    adapter_speed_khz: int = 0
    #: TCP port of the GDB server.
    gdb_port: int = 3333
    #: Attach to a GDB server that is already listening on ``gdb_host:gdb_port`` instead of
    #: starting one. ForgeM never starts, stops or signals that server (ADR 0005).
    attach: bool = False
    #: Host of the external GDB server; only loopback addresses are accepted.
    gdb_host: str = "127.0.0.1"
    #: After attaching, reset the target and load the program (otherwise symbols only).
    attach_load: bool = False
    #: Extra command-line arguments for the probe tool.
    extra_args: list[str] = field(default_factory=list)
    #: CMSIS-SVD file for the peripheral view (project-relative or absolute).
    svd_file: str = ""
    #: Stop at ``main`` after loading when a debug session starts.
    run_to_main: bool = True
    #: Erase the whole chip before programming (otherwise only touched sectors).
    erase_chip: bool = False
    #: Verify flash contents after programming.
    verify: bool = True
    #: Reset and run the target after programming.
    reset_after_flash: bool = True


#: capture categories a target may request; the shared file never grants them (ADR 0011)
RECORD_CATEGORIES = ("gdb-values", "trace", "peripheral-logs", "semihosting")


@dataclass
class RecordRequest:
    """What a session record of a target should capture or evaluate (the project file's ``record``).

    Shared with everyone who has the project, so it only *asks*: a category is captured only
    when it is also granted on this computer (``forgem.core.workspace``).  UART is always
    requested."""

    trace: bool = False
    peripheral_logs: list[str] = field(default_factory=list)
    semihosting: bool = False
    gdb_expressions: list[str] = field(default_factory=list)
    #: how long a recorded run lasts, in seconds (0: the command's own run time)
    run_limit_s: float = 0
    #: Checker assertions (:mod:`forgem.core.assertions`), validated on load and kept as written
    assertions: list[dict] = field(default_factory=list)

    def requested(self) -> dict[str, bool]:
        return {"gdb-values": bool(self.gdb_expressions), "trace": self.trace,
                "peripheral-logs": bool(self.peripheral_logs), "semihosting": self.semihosting}

    @classmethod
    def from_dict(cls, data: Any) -> "RecordRequest":
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise ProjectError("target option 'record' must be an object")
        request = cls()
        for key in ("trace", "semihosting"):
            if key in data:
                if not isinstance(data[key], bool):
                    raise ProjectError(f"record option '{key}' must be true or false")
                setattr(request, key, data[key])
        for key in ("peripheral_logs", "gdb_expressions"):
            if key in data:
                value = data[key]
                if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
                    raise ProjectError(f"record option '{key}' must be a list of names")
                setattr(request, key, list(value))
        if "run_limit_s" in data:
            value = data["run_limit_s"]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 3600:
                raise ProjectError("record option 'run_limit_s' must be a number of seconds from 0 to 3600")
            request.run_limit_s = value
        if "assertions" in data:
            value = data["assertions"]
            from forgem.core.assertions import AssertionDefinitionError, validate
            try:
                validate(value)
            except AssertionDefinitionError as exc:
                raise ProjectError(str(exc)) from None
            request.assertions = copy.deepcopy(value)
        return request


@dataclass
class Target:
    """One build configuration (e.g. Debug / Release) of a project."""

    name: str = "Debug"
    device: str = ""
    #: GCC ``-mcpu`` value, e.g. ``cortex-m4``.
    cpu: str = "cortex-m3"
    #: Floating point ABI: ``"soft"``, ``"softfp"`` or ``"hard"``.
    float_abi: str = "soft"
    #: GCC ``-mfpu`` value used when ``float_abi`` is not ``soft``.
    fpu: str = ""
    optimization: str = "-Og"
    debug_info: bool = True
    c_standard: str = "gnu11"
    cxx_standard: str = "gnu++17"
    defines: list[str] = field(default_factory=list)
    include_paths: list[str] = field(default_factory=list)
    #: Extra flags for every C file / C++ file / assembler file / the linker.
    c_flags: list[str] = field(default_factory=lambda: ["-Wall", "-ffunction-sections", "-fdata-sections"])
    cxx_flags: list[str] = field(default_factory=lambda: ["-fno-exceptions", "-fno-rtti"])
    asm_flags: list[str] = field(default_factory=list)
    ld_flags: list[str] = field(default_factory=lambda: ["-Wl,--gc-sections"])
    #: Libraries passed to the linker (``m`` -> ``-lm``, or paths to ``.a`` files).
    libraries: list[str] = field(default_factory=list)
    linker_script: str = ""
    #: Use newlib-nano (``--specs=nano.specs``) - much smaller printf etc.
    use_nano_specs: bool = True
    #: Use ``--specs=nosys.specs`` (stub system calls).
    use_nosys_specs: bool = True
    #: Output folder, relative to the project ("" = ``build/<target name>``).
    output_dir: str = ""
    #: Base name of the .elf/.hex/.bin ("" = project name).
    output_name: str = ""
    make_hex: bool = True
    make_bin: bool = True
    #: Project-relative paths of files that are excluded from this target's build.
    excluded_files: list[str] = field(default_factory=list)
    debug: DebugSettings = field(default_factory=DebugSettings)
    #: what a session record of this target should capture or evaluate (ADR 0011); grants nothing
    record: RecordRequest = field(default_factory=RecordRequest)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        if self.record == RecordRequest():
            data.pop("record")             # an unchanged file stays unchanged
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Target":
        data = dict(data)
        # Hand-edited files: accept a single string where a list is expected,
        # refuse anything else instead of failing later in the build.
        for key in ("defines", "include_paths", "c_flags", "cxx_flags", "asm_flags", "ld_flags",
                    "libraries", "excluded_files"):
            if isinstance(data.get(key), str):
                data[key] = [data[key]]
            elif key in data and not isinstance(data[key], list):
                raise ProjectError(f"target option '{key}' must be a list")
        dbg = DebugSettings(**_filter_known(DebugSettings, data.pop("debug", {}) or {}))
        request = RecordRequest.from_dict(data.pop("record", None))
        tgt = cls(**_filter_known(cls, data))
        tgt.debug = dbg
        tgt.record = request
        return tgt


@dataclass
class Group:
    """A named folder in the project tree holding source files."""

    name: str
    files: list[str] = field(default_factory=list)


@dataclass
class Project:
    """A ForgeM project: source groups plus one or more build targets."""

    name: str = "untitled"
    groups: list[Group] = field(default_factory=list)
    targets: list[Target] = field(default_factory=lambda: [Target()])
    active_target: str = "Debug"
    #: Absolute path of the ``.forgem`` file (not stored in the file itself).
    path: str = ""
    #: Free-form notes written by importers etc.
    notes: list[str] = field(default_factory=list)

    # ------------------------------------------------------------------ paths
    @property
    def directory(self) -> str:
        """Folder containing the project file (cwd if never saved)."""
        return os.path.dirname(os.path.abspath(self.path)) if self.path else os.getcwd()

    def abspath(self, rel: str) -> str:
        """Turn a project-relative path into an absolute, normalised one."""
        if not rel:
            return ""
        rel = os.path.expanduser(rel)
        if os.path.isabs(rel):
            return os.path.normpath(rel)
        return os.path.normpath(os.path.join(self.directory, rel))

    def relpath(self, path: str) -> str:
        """Turn an absolute path into a project-relative one (forward slashes)."""
        path = os.path.abspath(path)
        try:
            rel = os.path.relpath(path, self.directory)
        except ValueError:  # different drive on Windows
            rel = path
        return rel.replace(os.sep, "/")

    # ---------------------------------------------------------------- targets
    def target(self, name: str | None = None) -> Target:
        """Return the target called ``name`` (default: the active one)."""
        wanted = name or self.active_target
        for t in self.targets:
            if t.name == wanted:
                return t
        if name is None and self.targets:
            return self.targets[0]  # stale active_target: fall back gracefully
        raise ProjectError(f"no target named {wanted!r}")

    def add_target(self, name: str, copy_from: str | None = None) -> Target:
        """Create a new target, optionally cloned from an existing one."""
        if any(t.name == name for t in self.targets):
            raise ProjectError(f"target {name!r} already exists")
        base = copy.deepcopy(self.target(copy_from)) if copy_from else Target()
        base.name = name
        self.targets.append(base)
        return base

    # ----------------------------------------------------------------- groups
    def group(self, name: str, create: bool = False) -> Group | None:
        for g in self.groups:
            if g.name == name:
                return g
        if create:
            g = Group(name)
            self.groups.append(g)
            return g
        return None

    def add_file(self, group_name: str, path: str) -> str:
        """Add a file (absolute or relative) to a group; returns its stored path."""
        rel = self.relpath(path) if os.path.isabs(path) else path.replace("\\", "/")
        grp = self.group(group_name, create=True)
        if rel not in grp.files:
            grp.files.append(rel)
        return rel

    def remove_file(self, rel: str) -> bool:
        """Remove a file from every group.  Returns True if it was present."""
        found = False
        for g in self.groups:
            if rel in g.files:
                g.files.remove(rel)
                found = True
        return found

    def remove_group(self, name: str) -> None:
        self.groups = [g for g in self.groups if g.name != name]

    def all_files(self) -> list[str]:
        """Every file in every group, in tree order, without duplicates."""
        seen: dict[str, None] = {}
        for g in self.groups:
            for f in g.files:
                seen.setdefault(f, None)
        return list(seen)

    def source_files(self, target: Target | None = None) -> list[str]:
        """Files the given target compiles or links (headers/other skipped)."""
        target = target or self.target()
        excluded = set(target.excluded_files)
        return [
            f for f in self.all_files()
            if f not in excluded and file_kind(f) in {"c", "cxx", "asm", "object", "library"}
        ]

    # --------------------------------------------------------- serialisation
    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "forgem_format": FORMAT_VERSION,
            "name": self.name,
            "active_target": self.active_target,
            "groups": [{"name": g.name, "files": list(g.files)} for g in self.groups],
            "targets": [t.to_dict() for t in self.targets],
        }
        if self.notes:
            d["notes"] = list(self.notes)
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any], path: str = "") -> "Project":
        if not isinstance(data, dict):
            raise ProjectError("project file must contain a JSON object")
        version = data.get("forgem_format", FORMAT_VERSION)
        if not isinstance(version, int) or version > FORMAT_VERSION:
            raise ProjectError(
                f"project format {version!r} is newer than this ForgeM supports ({FORMAT_VERSION})"
            )
        groups = []
        raw_groups = data.get("groups", [])
        raw_targets = data.get("targets", [])
        if not isinstance(raw_groups, list) or not isinstance(raw_targets, list):
            raise ProjectError("'groups' and 'targets' must be lists")
        for g in raw_groups:
            if not isinstance(g, dict) or "name" not in g or not isinstance(g.get("files", []), list):
                raise ProjectError("every group needs a 'name' and a list of 'files'")
            groups.append(Group(str(g["name"]), [str(f) for f in g.get("files", [])]))
        targets = []
        for t in raw_targets:
            if not isinstance(t, dict) or not isinstance(t.get("debug", {}) or {}, dict):
                raise ProjectError("every target must be an object (with an optional 'debug' object)")
            targets.append(Target.from_dict(t))
        targets = targets or [Target()]
        proj = cls(
            name=str(data.get("name", "untitled")),
            groups=groups,
            targets=targets,
            active_target=str(data.get("active_target", targets[0].name)),
            path=os.path.abspath(path) if path else "",
            notes=[str(n) for n in data.get("notes") or []] if isinstance(data.get("notes") or [], list)
            else [str(data["notes"])],
        )
        if proj.active_target not in {t.name for t in targets}:
            proj.active_target = targets[0].name
        return proj

    # -------------------------------------------------------------- file I/O
    @classmethod
    def load(cls, path: str | os.PathLike) -> "Project":
        path = str(path)
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except FileNotFoundError:
            raise ProjectError(f"project file not found: {path}") from None
        except json.JSONDecodeError as exc:
            raise ProjectError(f"{path}: not valid JSON ({exc})") from None
        return cls.from_dict(data, path)

    def save(self, path: str | os.PathLike | None = None) -> str:
        """Write the project as pretty JSON (atomically) and return its path."""
        if path:
            self.path = os.path.abspath(str(path))
        if not self.path:
            raise ProjectError("no path given for saving the project")
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, indent=2)
            fh.write("\n")
        os.replace(tmp, self.path)
        return self.path

    # ---------------------------------------------------------- build output
    def output_dir(self, target: Target | None = None) -> str:
        target = target or self.target()
        rel = target.output_dir or f"build/{target.name}"
        return self.abspath(rel)

    def output_base(self, target: Target | None = None) -> str:
        """Absolute path of the build output without extension (``.../blinky``)."""
        target = target or self.target()
        name = target.output_name or self.name or "firmware"
        safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in name)
        return os.path.join(self.output_dir(target), safe)

    def elf_path(self, target: Target | None = None) -> str:
        return self.output_base(target) + ".elf"
