"""The development tools ForgeM drives: what they are, where they are and how to install them.

One registry (:data:`TOOLS`) describes every external tool ForgeM integrates with.  The
Tool Manager, the Simulator Manager, Preferences > Toolchains and the start page all
read it, so a tool is described, detected and installed the same way everywhere.

* :func:`discover` finds each tool (through :mod:`forgem.core.toolchain`), runs it once
  to prove it works, reads its version and decides who owns the installation
  (:class:`Ownership`).  A path that exists but does not run is ``REPAIR_REQUIRED``,
  never "installed".
* :class:`ToolState` and :func:`transition` are the installation lifecycle.  The UI derives
  its buttons from the state; an impossible step raises instead of showing a
  contradictory screen.
* :func:`plan_install` says, before anything happens, what will be installed, how, where,
  roughly how big it is and whether an administrator password is needed.
  :func:`run_plan` carries it out: ForgeM-managed downloads go into ForgeM's own folder
  (SHA-256 checked where the publisher provides a checksum); system packages go through
  ``pkexec apt-get install`` from the distribution's configured repositories only.
  ForgeM never adds a repository, never runs a downloaded script as root and never
  stores a password.
"""

from __future__ import annotations

import enum
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field

from forgem.core.settings import Settings, config_dir


class Requirement(str, enum.Enum):
    REQUIRED = "required"          # the default build/debug workflow needs it
    RECOMMENDED = "recommended"    # most people want it (probe support)
    OPTIONAL = "optional"


class Ownership(str, enum.Enum):
    NONE = "none"                  # not installed
    SYSTEM = "system"              # the operating system's package manager owns it
    MANAGED = "managed"            # ForgeM downloaded it into its own folder
    CUSTOM = "custom"              # the person chose this executable in Preferences
    USER = "user"                  # installed by hand somewhere else (PATH, /opt, xPack…)


OWNERSHIP_TEXT = {
    Ownership.NONE: "Not installed",
    Ownership.SYSTEM: "System package",
    Ownership.MANAGED: "Installed by ForgeM",
    Ownership.CUSTOM: "Custom path (Preferences)",
    Ownership.USER: "User installation",
}


class ToolState(str, enum.Enum):
    NOT_DETECTED = "not_detected"
    DETECTING = "detecting"
    INSTALLED = "installed"
    INCOMPATIBLE = "incompatible"          # runs, but this ForgeM cannot use it
    MISSING_DEPENDENCY = "missing_dependency"
    UPDATE_AVAILABLE = "update_available"  # ForgeM-managed, older than the version ForgeM ships
    DOWNLOADING = "downloading"
    VERIFYING = "verifying"
    EXTRACTING = "extracting"
    INSTALLING = "installing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLING = "cancelling"
    CANCELLED = "cancelled"
    REMOVING = "removing"
    REPAIR_REQUIRED = "repair_required"    # a path exists but the program does not run


#: States in which work is under way: the row shows progress and offers no other action.
BUSY = frozenset({ToolState.DETECTING, ToolState.DOWNLOADING, ToolState.VERIFYING, ToolState.EXTRACTING,
                  ToolState.INSTALLING, ToolState.CANCELLING, ToolState.REMOVING})
#: States in which the tool is present and usable.
PRESENT = frozenset({ToolState.INSTALLED, ToolState.UPDATE_AVAILABLE, ToolState.SUCCEEDED})

_IDLE = (ToolState.NOT_DETECTED, ToolState.INSTALLED, ToolState.INCOMPATIBLE, ToolState.MISSING_DEPENDENCY,
         ToolState.UPDATE_AVAILABLE, ToolState.SUCCEEDED, ToolState.FAILED, ToolState.CANCELLED,
         ToolState.REPAIR_REQUIRED)
_WORK = (ToolState.DOWNLOADING, ToolState.VERIFYING, ToolState.EXTRACTING, ToolState.INSTALLING)

#: event -> {from-state: to-state}.  Anything else is a programming error.
TRANSITIONS: dict[str, dict[ToolState, ToolState]] = {
    "detect": {s: ToolState.DETECTING for s in _IDLE},
    "start": {s: ToolState.DOWNLOADING for s in _IDLE if s not in (ToolState.INSTALLED, ToolState.SUCCEEDED)},
    "reinstall": {s: ToolState.DOWNLOADING for s in _IDLE},
    "stage_verify": {s: ToolState.VERIFYING for s in _WORK},
    "stage_extract": {s: ToolState.EXTRACTING for s in _WORK},
    "stage_install": {s: ToolState.INSTALLING for s in _WORK},
    "succeed": {s: ToolState.SUCCEEDED for s in _WORK},
    "fail": {**{s: ToolState.FAILED for s in _WORK}, ToolState.CANCELLING: ToolState.FAILED,
             ToolState.REMOVING: ToolState.FAILED, ToolState.DETECTING: ToolState.FAILED},
    "cancel": {s: ToolState.CANCELLING for s in _WORK},
    "cancelled": {ToolState.CANCELLING: ToolState.CANCELLED, **{s: ToolState.CANCELLED for s in _WORK}},
    "remove": {ToolState.INSTALLED: ToolState.REMOVING, ToolState.UPDATE_AVAILABLE: ToolState.REMOVING,
               ToolState.SUCCEEDED: ToolState.REMOVING, ToolState.REPAIR_REQUIRED: ToolState.REMOVING},
}


class TransitionError(ValueError):
    pass


def transition(state: ToolState, event: str, detected: ToolState | None = None) -> ToolState:
    """The state after ``event``.  ``detected`` finishes a ``"detected"`` or ``"removed"``
    event with what discovery found (installed, not detected, repair required…)."""
    if event in ("detected", "removed"):
        expected = ToolState.DETECTING if event == "detected" else ToolState.REMOVING
        if state is not expected or detected is None:
            raise TransitionError(f"{event} while {state.value}")
        return detected
    table = TRANSITIONS.get(event)
    if table is None or state not in table:
        raise TransitionError(f"cannot {event} while {state.value}")
    return table[state]


@dataclass(frozen=True)
class InstallMethod:
    kind: str                      # "apt" or "managed"
    packages: tuple[str, ...] = ()  # apt package names
    installer: str = ""            # managed: key in :data:`MANAGED_INSTALLERS`
    version: str = ""              # managed: version ForgeM installs
    size: str = ""                 # human estimate shown before installing
    checksum: str = ""             # how the download is verified ("" = HTTPS only)
    platforms: tuple[str, ...] = ("linux",)
    machines: tuple[str, ...] = ()  # empty = any CPU architecture


@dataclass(frozen=True)
class ToolSpec:
    id: str
    name: str
    category: str
    description: str
    requirement: Requirement
    #: Attribute of :class:`forgem.core.toolchain.Toolchain` that holds the path.
    attr: str
    #: Settings field with an explicit path chosen by the person ("" = none).
    setting: str = ""
    #: Other Toolchain attributes that must also be found for the tool to be complete.
    companions: tuple[str, ...] = ()
    methods: tuple[InstallMethod, ...] = ()
    docs: str = "toolchains"
    icon: str = "settings"
    #: Regular expression whose first group is the version in ``--version`` output.
    version_re: str = r"(\d+\.\d+(?:\.\d+)?(?:[\w.\-+]*)?)"
    version_args: tuple[str, ...] = ("--version",)
    used_for: str = ""


CATEGORIES = ["Compiler toolchains", "Debuggers", "Debug probe support", "Simulators", "Optional utilities"]

_DEB = ("linux",)
TOOLS: list[ToolSpec] = [
    ToolSpec("arm-gcc", "Arm GNU Toolchain", "Compiler toolchains",
             "GCC for Cortex-M with the newlib C library. Compiles and links every ForgeM project.",
             Requirement.REQUIRED, "gcc", setting="toolchain_dir",
             methods=(InstallMethod("apt", ("gcc-arm-none-eabi", "libnewlib-arm-none-eabi"), size="about 600 MB",
                                    platforms=_DEB),),
             docs="toolchains", icon="build", version_re=r"\)\s*(\d+\.\d+\.\d+)", used_for="Build"),
    ToolSpec("arm-binutils", "Arm binutils", "Compiler toolchains",
             "objcopy, size and objdump: make .hex/.bin images, report memory use and disassemble.",
             Requirement.REQUIRED, "objcopy", setting="toolchain_dir", companions=("size", "objdump"),
             methods=(InstallMethod("apt", ("binutils-arm-none-eabi",), size="about 15 MB", platforms=_DEB),),
             icon="analysis", version_re=r"\)\s*(\d+\.\d+(?:\.\d+)?)", used_for="Build, Firmware Analysis"),
    ToolSpec("arm-gxx", "G++ for Arm (C++)", "Compiler toolchains",
             "The C++ compiler and libstdc++ for projects with .cpp sources.",
             Requirement.OPTIONAL, "gxx", setting="toolchain_dir",
             methods=(InstallMethod("apt", ("gcc-arm-none-eabi", "libstdc++-arm-none-eabi-newlib"),
                                    size="about 250 MB", platforms=_DEB),),
             icon="file_cpp", version_re=r"\)\s*(\d+\.\d+\.\d+)", used_for="C++ projects"),
    ToolSpec("gdb", "GDB for Arm", "Debuggers",
             "The debugger ForgeM drives over GDB/MI: breakpoints, stepping, variables and memory.",
             Requirement.REQUIRED, "gdb", setting="gdb_path",
             methods=(InstallMethod("apt", ("gdb-multiarch",), size="about 20 MB", platforms=_DEB),),
             docs="debugging", icon="bug", version_re=r"GNU gdb[^\n]*?(\d+\.\d+(?:\.\d+)?)",
             used_for="Debugging, Simulator"),
    ToolSpec("openocd", "OpenOCD", "Debug probe support",
             "Connects ST-LINK, CMSIS-DAP, J-Link and other probes for flashing and debugging.",
             Requirement.RECOMMENDED, "openocd", setting="openocd_path",
             methods=(InstallMethod("apt", ("openocd",), size="about 10 MB", platforms=_DEB),),
             docs="debugging", icon="chip", version_re=r"Open On-Chip Debugger\s+(\d+\.\d+\.\d+)",
             used_for="Flash, hardware debugging"),
    ToolSpec("pyocd", "pyOCD", "Debug probe support",
             "Python debug server for CMSIS-DAP probes, with CMSIS-Pack target support.",
             Requirement.OPTIONAL, "pyocd", setting="pyocd_path",
             methods=(InstallMethod("apt", ("python3-pyocd",), size="about 30 MB", platforms=_DEB),),
             docs="debugging", icon="chip", version_re=r"(\d+\.\d+\.\d+)", used_for="Flash, hardware debugging"),
    ToolSpec("renode", "Renode", "Simulators",
             "Simulates whole chips (STM32F103, STM32F4, nRF52) with GPIO, UART, timers and interrupts.",
             Requirement.OPTIONAL, "renode", setting="renode_path",
             methods=(InstallMethod("managed", installer="renode", version="1.17.1", size="about 70 MB",
                                    checksum="SHA-256", platforms=_DEB, machines=("x86_64", "amd64")),),
             docs="tools", icon="simulate", version_re=r"v?(\d+\.\d+\.\d+)",
             used_for="Simulator (whole-chip models)"),
    ToolSpec("qemu", "QEMU for Arm", "Simulators",
             "Emulates the Cortex-M core, NVIC and SysTick on generic boards (no vendor peripherals).",
             Requirement.OPTIONAL, "qemu", setting="qemu_path",
             methods=(InstallMethod("managed", installer="qemu", version="9.2.4-1", size="about 25 MB",
                                    checksum="SHA-256", platforms=_DEB, machines=("x86_64", "amd64")),
                      InstallMethod("apt", ("qemu-system-arm",), size="about 60 MB", platforms=_DEB)),
             docs="tools", icon="simulate", version_re=r"version\s+(\d+\.\d+\.\d+)",
             used_for="Simulator (core only)"),
    ToolSpec("make", "GNU Make", "Optional utilities",
             "Detected for your own scripts. ForgeM's builder calls GCC directly and does not need it.",
             Requirement.OPTIONAL, "make",
             methods=(InstallMethod("apt", ("make",), size="about 2 MB", platforms=_DEB),),
             docs="toolchains", icon="terminal", version_re=r"GNU Make\s+(\d+\.\d+(?:\.\d+)?)",
             used_for="Not used by the ForgeM builder"),
]

#: Tools people ask about that ForgeM does not drive yet (shown as "not integrated", never as missing).
NOT_INTEGRATED = [("CMake", "ForgeM generates its own build; CMake projects are not imported yet."),
                  ("Ninja", "Not used: the builder schedules compile jobs itself."),
                  ("clangd", "Code intelligence uses ForgeM's own indexer, not a language server.")]

SPEC = {spec.id: spec for spec in TOOLS}
_PKG_NAME = re.compile(r"^[a-z0-9][a-z0-9+.\-]+$")


@dataclass
class ToolStatus:
    spec: ToolSpec
    path: str = ""
    version: str = ""
    ownership: Ownership = Ownership.NONE
    state: ToolState = ToolState.NOT_DETECTED
    detail: str = ""               # one-line explanation (missing companion, run error…)
    companions: dict[str, str] = field(default_factory=dict)
    #: How the executable was found (``configured``, ``path``, ``managed``…) and other installations seen.
    source: str = ""
    alternatives: tuple[str, ...] = ()
    #: Health and compatibility from :mod:`forgem.core.health` (``None`` until the tool was run).
    health: object = None

    @property
    def present(self) -> bool:
        return self.state in PRESENT

    @property
    def busy(self) -> bool:
        return self.state in BUSY


# ------------------------------------------------------------------ discovery
def managed_root() -> str:
    return os.path.join(config_dir(), "tools")


def _inside(path: str, folder: str) -> bool:
    try:
        return os.path.commonpath([os.path.realpath(path), os.path.realpath(folder)]) == os.path.realpath(folder)
    except ValueError:              # different drives on Windows
        return False


def ownership_of(path: str, explicit: str = "", system_prefixes: tuple[str, ...] = ("/usr/bin", "/usr/sbin",
                                                                                    "/bin", "/usr/lib")) -> Ownership:
    """Who owns ``path``: ForgeM's tools folder, the person's explicit choice, the OS, or the person."""
    if not path:
        return Ownership.NONE
    if _inside(path, managed_root()):
        return Ownership.MANAGED
    if explicit:
        return Ownership.CUSTOM
    if any(_inside(path, prefix) for prefix in system_prefixes):
        return Ownership.SYSTEM
    return Ownership.USER


def _default_runner(argv: list[str], timeout: float) -> tuple[int, str]:
    """Run ``argv`` through the bounded probe (no shell, capped output, process tree killed on timeout)."""
    from forgem.core.probe import ProbeOutcome, run_probe
    result = run_probe(argv, timeout)
    if result.outcome is ProbeOutcome.NOT_STARTED:
        raise OSError(result.error)
    if result.outcome in (ProbeOutcome.TIMEOUT, ProbeOutcome.CANCELLED):
        raise subprocess.TimeoutExpired(argv, timeout)
    return (result.exit_code if result.exit_code is not None else 1), result.output


def read_version(spec: ToolSpec, output: str) -> str:
    match = re.search(spec.version_re, output)
    return match.group(1) if match else ""


def _managed_version(spec: ToolSpec, path: str) -> str:
    """The version folder a ForgeM-managed install lives in (``tools/<tool>/<version>/…``)."""
    rel = os.path.relpath(os.path.realpath(path), os.path.realpath(managed_root())).split(os.sep)
    return rel[1] if len(rel) > 2 else ""


def _version_key(text: str) -> tuple:
    return tuple(int(part) if part.isdigit() else 0 for part in re.split(r"[.\-]", text))


def verify(status: ToolStatus, runner=None, timeout: float = 15.0, negotiate: bool | None = None,
           missing: tuple[str, ...] = (), service=None, force: bool = False) -> ToolStatus:
    """Run the tool once.  It is *installed* only if it starts and prints a version.

    With no ``runner`` the check goes through the shared :class:`~forgem.core.health.HealthService`
    (bounded, cached, feature-negotiated).  An injected ``runner(argv, timeout) -> (code, output)``
    is used as given, without feature negotiation unless ``negotiate`` says otherwise."""
    from forgem.core import health as hs
    spec = status.spec
    request = hs.ToolRequest(spec.id, status.path, negotiate=(runner is None) if negotiate is None else negotiate,
                             missing_companions=missing, version_args=spec.version_args, timeout=timeout)
    if runner is None:
        ticket = (service or hs.default_service()).request(request, force=force)
        found = ticket.wait(hs.VERSION_TIMEOUT + hs.FEATURE_TIMEOUT + 15)
        if found is None:
            status.state = ToolState.REPAIR_REQUIRED
            status.detail = f"{os.path.basename(status.path)}: the check was cancelled."
            return status
    else:
        found = hs.inspect_tool(request, hs.adapt_runner(runner))
    return apply_health(status, found)


def apply_health(status: ToolStatus, found) -> ToolStatus:
    """Classify ``status`` from one :class:`~forgem.core.health.ToolHealth` answer."""
    from forgem.core import health as hs
    spec = status.spec
    status.health = found
    status.version = found.version_text or read_version(spec, found.banner)
    if found.state in (hs.HealthState.PROBE_FAILED, hs.HealthState.UNRESPONSIVE):
        status.state = ToolState.REPAIR_REQUIRED
        status.detail = found.reason
        return status
    if found.state is hs.HealthState.INCOMPATIBLE:
        status.state = ToolState.INCOMPATIBLE
        status.detail = found.reason
        return status
    status.state = ToolState.INSTALLED
    if found.compat is hs.Compat.MISSING_DEPENDENCY:
        status.state = ToolState.MISSING_DEPENDENCY
        status.detail = found.reason
        return status
    if found.state is hs.HealthState.LIMITED:
        status.detail = found.reason
    elif found.state is hs.HealthState.UNKNOWN or found.compat is hs.Compat.UNRECOGNIZED:
        status.detail = "It runs, but its version text was not recognised."
    if status.ownership is Ownership.MANAGED:
        managed = next((m for m in spec.methods if m.kind == "managed"), None)
        have = _managed_version(spec, status.path)
        if managed and have and _version_key(have) < _version_key(managed.version):
            status.state = ToolState.UPDATE_AVAILABLE
            status.detail = f"ForgeM now installs {spec.name} {managed.version}."
    return status


def discover(settings: Settings | None = None, runner=None, ids: list[str] | None = None,
             toolchain=None, negotiate: bool | None = None, service=None, force: bool = False,
             probe: bool = True) -> list[ToolStatus]:
    """Find, run and classify every registered tool (or only ``ids``).

    With ``probe=False`` nothing is run: a found tool takes its cached health answer, or stays
    ``DETECTING`` until a probing pass (off the GUI thread) answers it."""
    from forgem.core.toolchain import detect
    settings = settings or Settings.load()
    tc = toolchain or detect(settings)
    result = []
    for spec in TOOLS:
        if ids is not None and spec.id not in ids:
            continue
        path = getattr(tc, spec.attr, "") or ""
        explicit = getattr(settings, spec.setting, "") if spec.setting else ""
        status = ToolStatus(spec, path=path, ownership=ownership_of(path, explicit))
        status.companions = {name: getattr(tc, name, "") or "" for name in spec.companions}
        found = getattr(tc, "resolutions", {}).get(spec.attr)
        if found is not None:
            status.source, status.alternatives = found.source, found.alternatives
        if not path:
            status.state = ToolState.NOT_DETECTED
            status.detail = (found.problem if found is not None and found.problem else
                             "Not found on PATH, in the configured folders or in ForgeM's tools folder.")
        else:
            missing = tuple(tc.prefix + name for name, found_path in status.companions.items() if not found_path)
            if probe:
                verify(status, runner, negotiate=negotiate, missing=missing, service=service, force=force)
            else:
                from forgem.core import health as hs
                cached = (service or hs.default_service()).lookup(spec.id, path)
                if cached is not None and cached.state is not hs.HealthState.STALE:
                    apply_health(status, cached)
                else:
                    status.state = ToolState.DETECTING
        result.append(status)
    return result


def summary(statuses: list[ToolStatus]) -> dict:
    required = [s for s in statuses if s.spec.requirement is Requirement.REQUIRED]
    return {"ready": sum(s.present for s in statuses), "total": len(statuses),
            "required_missing": [s.spec.id for s in required if not s.present]}


def capabilities(tool_id: str) -> str:
    """What a simulator can actually run, from the models ForgeM ships (never a promise
    to simulate an arbitrary microcontroller)."""
    from forgem.core import simulator
    if tool_id == "renode":
        chips = ", ".join(p.description.split(" with ")[0] for p in simulator.RENODE_PLATFORMS)
        return (f"Whole-chip models with peripherals: {chips}. Other devices fall back to QEMU "
                "(core only).")
    if tool_id == "qemu":
        boards = ", ".join(f"{m.name} ({m.description.split('(')[-1].rstrip(')')})" for m in simulator.MACHINES)
        return (f"Generic boards: {boards}. Cortex-M core, NVIC and SysTick only - vendor peripherals "
                "(GPIO, UART registers of your chip) are not modelled.")
    return ""


# ------------------------------------------------------------------ installing
@dataclass
class PlanStep:
    tool: str                      # ToolSpec.id (first tool when apt packages are shared)
    method: InstallMethod
    location: str
    privileges: str                # "none" or "administrator (pkexec)"
    command: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)


@dataclass
class InstallPlan:
    steps: list[PlanStep] = field(default_factory=list)
    unavailable: dict[str, str] = field(default_factory=dict)   # tool id -> reason

    @property
    def needs_admin(self) -> bool:
        return any(step.method.kind == "apt" for step in self.steps)


def platform_info() -> tuple[str, str]:
    import platform
    plat = "linux" if sys.platform.startswith("linux") else sys.platform
    return plat, platform.machine().lower()


def apt_available(which=shutil.which) -> bool:
    return bool(which("apt-get") and which("dpkg"))


#: The programs install-method choices look up on PATH (see :func:`package_commands`).
PACKAGE_COMMANDS = ("apt-get", "dpkg", "pkexec")


def package_commands(which=shutil.which) -> dict[str, str]:
    """Look up :data:`PACKAGE_COMMANDS` once.  PATH lookups can hang on an unreachable
    folder, so the GUI calls this on a worker thread and answers later questions from
    :func:`which_snapshot`."""
    return {name: path for name in PACKAGE_COMMANDS if (path := which(name))}


def which_snapshot(found: dict[str, str]):
    """A ``which`` that answers from a :func:`package_commands` result without touching PATH."""
    return lambda name: found.get(name)


def apt_command(packages: list[str], which=shutil.which, reinstall: bool = False) -> list[str]:
    """``pkexec apt-get install`` for registry package names only (never free text).

    ``reinstall`` adds ``--reinstall``: without it apt does nothing for a package that is
    already installed, and a Reinstall action that changes nothing would be a lie."""
    for name in packages:
        if not _PKG_NAME.match(name):
            raise ValueError(f"not a package name: {name!r}")
    elevate = ["pkexec"] if which("pkexec") else []
    return [*elevate, "apt-get", "install", "--yes", *(["--reinstall"] if reinstall else []), "--", *packages]


def choose_method(spec: ToolSpec, plat: str, machine: str, prefer: str = "", which=shutil.which):
    """The first usable install method for this computer, or (None, reason)."""
    reasons = []
    methods = sorted(spec.methods, key=lambda m: m.kind != prefer) if prefer else list(spec.methods)
    for method in methods:
        if plat not in method.platforms:
            reasons.append(f"{method.kind}: not available on {plat}")
            continue
        if method.machines and machine not in method.machines:
            reasons.append(f"ForgeM's download is for x86-64 Linux, this computer is {machine}")
            continue
        if method.kind == "apt" and not apt_available(which):
            reasons.append("this system has no apt package manager")
            continue
        return method, ""
    return None, "; ".join(reasons) or "no install method is known for this tool"


def plan_install(ids: list[str], prefer: dict[str, str] | None = None, which=shutil.which,
                 info: tuple[str, str] | None = None, reinstall: bool = False) -> InstallPlan:
    """What installing ``ids`` will do.  Packages shared by several tools are installed once."""
    plat, machine = info or platform_info()
    plan = InstallPlan()
    apt_packages: list[str] = []
    apt_tools: list[str] = []
    for tool_id in ids:
        spec = SPEC[tool_id]
        method, reason = choose_method(spec, plat, machine, (prefer or {}).get(tool_id, ""), which)
        if method is None:
            plan.unavailable[tool_id] = reason
        elif method.kind == "apt":
            apt_tools.append(tool_id)
            apt_packages += [p for p in method.packages if p not in apt_packages]
        else:
            location = os.path.join(managed_root(), "renode" if method.installer == "renode" else "qemu-arm",
                                    method.version)
            plan.steps.append(PlanStep(tool_id, method, location, "none", tools=[tool_id]))
    if apt_packages:
        method = InstallMethod("apt", tuple(apt_packages),
                               size=" + ".join(SPEC[t].methods[0].size for t in apt_tools if SPEC[t].methods))
        plan.steps.insert(0, PlanStep(apt_tools[0], method, "/usr (system packages)",
                                      "administrator (pkexec)", apt_command(apt_packages, which, reinstall),
                                      apt_tools))
    return plan


def _managed_installers():
    from forgem.core import simulator
    return {"renode": simulator.install_renode, "qemu": simulator.install_qemu}


def can_install(spec: ToolSpec, info: tuple[str, str] | None = None, which=shutil.which) -> bool:
    plat, machine = info or platform_info()
    return choose_method(spec, plat, machine, which=which)[0] is not None


def can_reinstall(status: ToolStatus, info: tuple[str, str] | None = None, which=shutil.which) -> bool:
    """Reinstall is real only for system packages (``apt-get --reinstall``).  A ForgeM-managed
    copy that works is left alone (Update installs a newer version beside it; Repair
    replaces a broken one), and a copy the person installed is theirs."""
    if not status.present or status.ownership is not Ownership.SYSTEM:
        return False
    plat, machine = info or platform_info()
    method = choose_method(status.spec, plat, machine, prefer="apt", which=which)[0]
    return method is not None and method.kind == "apt"


def primary_action(status: ToolStatus, installable: bool) -> tuple[str, str]:
    """The one action a tool row offers for its state: (key, button text).

    An installed tool is never offered an ordinary *Install*; reinstalling is an explicit
    choice in the row's More menu.  A broken copy the person chose or installed by hand is
    offered *Browse…*: installing a package would not repair their path."""
    state = status.state
    if state in BUSY:
        return "cancel", "Cancel"
    if state is ToolState.UPDATE_AVAILABLE:
        return "update", "Update"
    if state in PRESENT:
        return "verify", "Verify"
    if state is ToolState.REPAIR_REQUIRED:
        repairable = installable and status.ownership in (Ownership.MANAGED, Ownership.SYSTEM)
        return ("repair", "Repair") if repairable else ("browse", "Browse…")
    if state in (ToolState.NOT_DETECTED, ToolState.FAILED, ToolState.CANCELLED, ToolState.MISSING_DEPENDENCY):
        return ("install", "Install") if installable else ("browse", "Browse…")
    return "browse", "Browse…"


def stage_event(text: str) -> str:
    """Map an installer's stage text to a lifecycle event ("" = no state change)."""
    lowered = text.lower()
    if "sha" in lowered or "verif" in lowered or "check" in lowered:
        return "stage_verify"
    if "unpack" in lowered or "extract" in lowered:
        return "stage_extract"
    if lowered.startswith("installing"):
        return "stage_install"
    return ""


#: Replaced by tests with fakes; never downloads during the regression suite.
MANAGED_INSTALLERS: dict | None = None


class Cancelled(Exception):
    """Raised from a progress callback to stop a managed download."""


def run_step(step: PlanStep, progress=None, stage=None, run=None) -> str:
    """Carry out one plan step.  ``stage(text)`` names what is happening; ``run(argv)``
    executes the package-manager command (returns ``(code, output)``)."""
    stage = stage or (lambda _t: None)
    if step.method.kind == "managed":
        installers = MANAGED_INSTALLERS if MANAGED_INSTALLERS is not None else _managed_installers()
        return installers[step.method.installer](progress=progress, status=stage)
    stage("Installing")
    run = run or (lambda argv: _default_runner(argv, 3600))
    code, output = run(step.command)
    if code == 126 or code == 127:
        raise PermissionError("Administrator authorization was cancelled or is not available.")
    if code != 0:
        tail = "\n".join(output.strip().splitlines()[-4:])
        raise RuntimeError(f"apt-get exited with status {code}.\n{tail}")
    return " ".join(step.method.packages)


def remove_managed(status: ToolStatus) -> str:
    """Delete a ForgeM-managed install.  Anything outside ForgeM's tools folder is refused."""
    if status.ownership is not Ownership.MANAGED or not status.path:
        raise PermissionError(f"{status.spec.name} was not installed by ForgeM; remove it with the tool that "
                              "installed it.")
    root = os.path.realpath(managed_root())
    rel = os.path.relpath(os.path.realpath(status.path), root).split(os.sep)
    if len(rel) < 3 or rel[0] in ("", ".", ".."):
        raise PermissionError("refusing to remove a folder outside ForgeM's tools folder")
    folder = os.path.join(root, rel[0], rel[1])
    shutil.rmtree(folder)
    return folder


def install_folder(status: ToolStatus) -> str:
    if not status.path:
        return ""
    if status.ownership is Ownership.MANAGED:
        root = os.path.realpath(managed_root())
        rel = os.path.relpath(os.path.realpath(status.path), root).split(os.sep)
        if len(rel) >= 2:
            return os.path.join(root, rel[0], rel[1])
    return os.path.dirname(os.path.realpath(status.path))
