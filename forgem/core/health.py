"""Installed-tool health: is it there, does it answer, which version, what can it do.

This module is Qt-free so the GUI, the CLI and the engine adapters share one answer.

* :func:`inspect_tool` runs one tool's bounded version probe (and, where the tool documents
  one, a feature probe), reads the version with :mod:`forgem.core.versions` and applies the
  :class:`CompatPolicy`.  It returns an immutable :class:`ToolHealth`.
* :class:`HealthService` runs those inspections on a small pool of daemon threads, caches
  them by (tool, executable path, environment), deduplicates concurrent requests, cancels a
  probe that is no longer wanted (killing its process tree) and discards a result that
  arrives after the configuration changed.

What health does **not** say: a tool that answers ``--version`` is *installed*; a version in
the tested list is *known to have been exercised*; neither proves that a board, a probe or a
firmware workflow works.  Compatibility boundaries are never invented: the production
policy lists only the versions ForgeM's real-engine tests ran against, and everything else
is reported as ``UNKNOWN`` (not blocked, not endorsed).
"""

from __future__ import annotations

import atexit
import enum
import hashlib
import os
import queue
import re
import sys
import threading
import time
from dataclasses import dataclass, field, replace
from typing import Callable

from forgem.core.probe import ProbeOutcome, ProbeResult, run_probe
from forgem.core.versions import Version, VersionInfo, extract, parse_version

SOFT_TTL = 300.0
MAX_AGE = 3600.0
FAILURE_TTL = 15.0
VERSION_TIMEOUT = 8.0
FEATURE_TIMEOUT = 8.0
WORKERS = 3
CACHE_LIMIT = 64


class HealthState(str, enum.Enum):
    NOT_CHECKED = "not-checked"
    CHECKING = "checking"
    AVAILABLE = "available"
    LIMITED = "limited"
    MISSING = "missing"
    INCOMPATIBLE = "incompatible"
    UNRESPONSIVE = "unresponsive"
    PROBE_FAILED = "probe-failed"
    UNKNOWN = "unknown"
    STALE = "stale"


class Compat(str, enum.Enum):
    TESTED = "tested"
    SUPPORTED = "supported"
    LIMITED = "limited"
    INCOMPATIBLE = "incompatible"
    UNRECOGNIZED = "unrecognized"
    UNKNOWN = "unknown"
    MISSING_DEPENDENCY = "missing-dependency"


STATE_TEXT = {
    HealthState.NOT_CHECKED: "Not checked", HealthState.CHECKING: "Checking…", HealthState.AVAILABLE: "Available",
    HealthState.LIMITED: "Available with limitations", HealthState.MISSING: "Not found",
    HealthState.INCOMPATIBLE: "Incompatible", HealthState.UNRESPONSIVE: "Not responding",
    HealthState.PROBE_FAILED: "Version check failed", HealthState.UNKNOWN: "Unknown", HealthState.STALE: "Out of date",
}
COMPAT_TEXT = {
    Compat.TESTED: "Tested version", Compat.SUPPORTED: "Supported version", Compat.LIMITED: "Limited",
    Compat.INCOMPATIBLE: "Incompatible", Compat.UNRECOGNIZED: "Version not recognized",
    Compat.UNKNOWN: "Untested version", Compat.MISSING_DEPENDENCY: "Missing companion tool",
}
#: States in which the tool answered and may be used (possibly with the restrictions listed).
USABLE = frozenset({HealthState.AVAILABLE, HealthState.LIMITED})


@dataclass(frozen=True)
class FileIdentity:
    realpath: str = ""
    mtime_ns: int = 0
    size: int = 0


def identity_of(path: str) -> FileIdentity:
    try:
        info = os.stat(path)
        return FileIdentity(os.path.realpath(path), info.st_mtime_ns, info.st_size)
    except OSError:
        return FileIdentity()


@dataclass(frozen=True)
class ToolRequest:
    tool_id: str
    path: str = ""
    source: str = ""
    problem: str = ""
    alternatives: tuple[str, ...] = ()
    missing_companions: tuple[str, ...] = ()
    negotiate: bool = True
    version_args: tuple[str, ...] = ("--version",)
    timeout: float = VERSION_TIMEOUT


@dataclass(frozen=True)
class ToolHealth:
    tool_id: str
    state: HealthState = HealthState.NOT_CHECKED
    path: str = ""
    source: str = ""
    version: Version | None = None
    vendor: str = ""
    build: str = ""
    raw_version: str = ""
    banner: str = ""
    probe: tuple[str, ...] = ()
    outcome: str = ""
    exit_code: int | None = None
    seconds: float = 0.0
    checked_at: float = 0.0
    compat: Compat = Compat.UNKNOWN
    reason: str = ""
    restrictions: tuple[tuple[str, str], ...] = ()
    features: tuple[str, ...] = ()
    negotiated: bool = False
    diagnostics: tuple[str, ...] = ()
    identity: FileIdentity = FileIdentity()
    alternatives: tuple[str, ...] = ()

    @property
    def usable(self) -> bool:
        return self.state in USABLE

    @property
    def version_text(self) -> str:
        return str(self.version) if self.version else ""

    def restriction(self, capability: str) -> str:
        return dict(self.restrictions).get(capability, "")

    def to_dict(self, redact=lambda text: text) -> dict:
        return {"tool": self.tool_id, "state": self.state.value, "path": redact(self.path), "source": self.source,
                "version": self.version_text, "vendor": self.vendor, "build": self.build,
                "banner": self.raw_version, "compat": self.compat.value, "reason": self.reason,
                "restrictions": dict(self.restrictions), "features": list(self.features),
                "negotiated": self.negotiated, "diagnostics": [redact(d) for d in self.diagnostics],
                "probe": {"outcome": self.outcome, "exit_code": self.exit_code, "seconds": round(self.seconds, 3)},
                "alternatives": [redact(a) for a in self.alternatives]}


# ------------------------------------------------------------------ compatibility policy
@dataclass(frozen=True)
class VersionRule:
    """A documented boundary.  ``minimum``/``maximum`` are inclusive release strings."""

    tool_id: str
    compat: Compat
    reason: str
    minimum: str = ""
    maximum: str = ""
    restricts: tuple[tuple[str, str], ...] = ()

    def covers(self, version: Version) -> bool:
        low, high = parse_version(self.minimum), parse_version(self.maximum)
        return (low is None or version >= low) and (high is None or version <= high)


@dataclass(frozen=True)
class CompatPolicy:
    """Which versions ForgeM has exercised, and which it knows are limited or broken.

    ``tested`` lists releases that ForgeM's real-engine tests ran against, on ``tested_platforms``
    only.  ``rules`` are explicit boundaries backed by upstream documentation or a reproduced
    failure.  The production policy has no rules: no minimum or maximum has been established."""

    tested: tuple[tuple[str, tuple[str, ...]], ...] = ()
    tested_platforms: tuple[str, ...] = ("linux",)
    rules: tuple[VersionRule, ...] = ()

    def evaluate(self, tool_id: str, version: Version | None, platform: str | None = None):
        """(Compat, reason, restrictions) for a parsed version."""
        if version is None:
            return Compat.UNRECOGNIZED, "The version text was not recognised, so compatibility is unknown.", ()
        for rule in self.rules:
            if rule.tool_id == tool_id and rule.covers(version):
                return rule.compat, rule.reason, rule.restricts
        plat = platform or sys.platform
        tested = dict(self.tested).get(tool_id, ())
        if any((known := parse_version(item)) is not None and version.same_release(known) for item in tested):
            if any(plat.startswith(name) for name in self.tested_platforms):
                return Compat.TESTED, (f"{version} is a release ForgeM's real-engine tests ran against "
                                       "(Linux x86-64; not a guarantee for every workflow)."), ()
            return Compat.UNKNOWN, (f"{version} was tested only on {', '.join(self.tested_platforms)}; "
                                    "it is not blocked on this platform."), ()
        if version.prerelease or version.development:
            return Compat.UNKNOWN, f"{version} is a pre-release or development build; ForgeM has not tested it.", ()
        return Compat.UNKNOWN, f"{version} has not been tested with ForgeM; nothing is blocked.", ()


DEFAULT_POLICY = CompatPolicy(tested=(
    ("arm-gcc", ("14.2.1",)), ("arm-binutils", ("2.44",)), ("gdb", ("16.3",)),
    ("renode", ("1.17.1",)), ("qemu", ("9.2.4",)),
))


# ------------------------------------------------------------------ feature negotiation
@dataclass(frozen=True)
class Negotiation:
    features: tuple[str, ...] = ()
    restrictions: tuple[tuple[str, str], ...] = ()
    incompatible: str = ""
    diagnostics: tuple[str, ...] = ()
    done: bool = False


Runner = Callable[..., ProbeResult]

GDB_PROBE = ("-nx", "--batch", "-ex", 'interpreter-exec mi "-list-features"',
             "-ex", "set architecture armv7", "-ex", "show architecture")


def negotiate_gdb(path: str, run: Runner, cancel: threading.Event | None = None) -> Negotiation:
    """Ask GDB (documented ``-list-features`` and ``set architecture``) what this build can do.

    ``-nx`` keeps init files out; nothing is loaded or connected."""
    result = run([path, *GDB_PROBE], FEATURE_TIMEOUT, cancel=cancel)
    if not result.ran:
        return Negotiation(diagnostics=(f"GDB feature probe: {result.outcome.value}"
                                        + (f" ({result.error})" if result.error else ""),))
    match = re.search(r"\^done,features=\[(.*?)\]", result.output)
    if not match:
        return Negotiation(diagnostics=("GDB feature probe: no MI feature list in the answer.",))
    features = tuple(re.findall(r'"([^"]+)"', match.group(1)))
    if not re.search(r'target architecture is set to "armv7', result.output):
        return Negotiation(features, incompatible="This GDB cannot debug Arm targets (use gdb-multiarch or "
                                                  "arm-none-eabi-gdb).", done=True)
    restrictions = []
    if "data-read-memory-bytes" not in features:
        restrictions.append(("memory", "This GDB lacks the MI command -data-read-memory-bytes."))
    if "pending-breakpoints" not in features:
        restrictions.append(("breakpoints", "This GDB lacks pending breakpoints (-break-insert -f)."))
    return Negotiation(features, tuple(restrictions), done=True)


def negotiate_qemu(path: str, run: Runner, cancel: threading.Event | None = None) -> Negotiation:
    """List the boards ``-machine help`` offers and compare them with the boards ForgeM maps."""
    from forgem.core.simulator import MACHINES
    result = run([path, "-machine", "help"], FEATURE_TIMEOUT, cancel=cancel)
    if not result.ran:
        return Negotiation(diagnostics=(f"QEMU machine list: {result.outcome.value}"
                                        + (f" ({result.error})" if result.error else ""),))
    names = set()
    listing = False
    for line in result.output.splitlines():
        if line.startswith("Supported machines"):
            listing = True
            continue
        if listing and line.strip():
            names.add(line.split()[0])
    if not names:
        return Negotiation(diagnostics=("QEMU machine list: no boards were listed.",))
    present = tuple(machine.name for machine in MACHINES if machine.name in names)
    missing = [machine.name for machine in MACHINES if machine.name not in names]
    features = tuple(f"board:{name}" for name in present)
    if not present:
        return Negotiation(features, incompatible="This QEMU offers none of the boards ForgeM maps "
                                                  "(netduino2, netduinoplus2, mps2-an385/an386/an500).", done=True)
    restrictions = tuple((f"board:{name}", f"This QEMU build has no '{name}' board.") for name in missing)
    return Negotiation(features, restrictions, done=True)


NEGOTIATORS = {"gdb": negotiate_gdb, "qemu": negotiate_qemu}


# ------------------------------------------------------------------ inspection
def adapt_runner(legacy) -> Runner:
    """Wrap a ``runner(argv, timeout) -> (code, output)`` callable (used by tests and older callers)."""
    import subprocess

    def run(argv, timeout=VERSION_TIMEOUT, cancel=None):
        started = time.monotonic()
        try:
            code, output = legacy(list(argv), timeout)
        except subprocess.TimeoutExpired:
            return ProbeResult(tuple(argv), ProbeOutcome.TIMEOUT, None, "", time.monotonic() - started)
        except (OSError, subprocess.SubprocessError) as exc:
            return ProbeResult(tuple(argv), ProbeOutcome.NOT_STARTED, None, "", time.monotonic() - started,
                               error=str(exc))
        return ProbeResult(tuple(argv), ProbeOutcome.OK if code == 0 else ProbeOutcome.EXIT_ERROR, code, output or "",
                           time.monotonic() - started)
    return run


def inspect_tool(request: ToolRequest, runner: Runner | None = None, cancel: threading.Event | None = None,
                 policy: CompatPolicy = DEFAULT_POLICY, clock: Callable[[], float] = time.time) -> ToolHealth:
    """Probe one tool and decide its health.  Never raises."""
    run = runner or run_probe
    base = ToolHealth(request.tool_id, path=request.path, source=request.source, checked_at=clock(),
                      alternatives=request.alternatives)
    if not request.path:
        return replace(base, state=HealthState.MISSING,
                       reason=request.problem or "Not found on PATH, in the configured folders or in ForgeM's tools folder.",
                       diagnostics=(request.problem,) if request.problem else ())
    identity = identity_of(request.path)
    result = run([request.path, *request.version_args], request.timeout, cancel=cancel)
    info: VersionInfo = extract(request.tool_id, result.output)
    base = replace(base, probe=result.argv, outcome=result.outcome.value, exit_code=result.exit_code,
                   seconds=result.seconds, raw_version=result.first_line, banner=result.output[:2000], identity=identity,
                   version=info.version, vendor=info.vendor, build=info.build)
    diagnostics = list(info.notes)
    if result.outcome is ProbeOutcome.CANCELLED:
        return replace(base, state=HealthState.UNKNOWN, reason="The check was cancelled.")
    if result.outcome is ProbeOutcome.TIMEOUT:
        return replace(base, state=HealthState.UNRESPONSIVE, reason=(
            f"{os.path.basename(request.path)} did not answer within {request.timeout:g} s and was stopped."))
    if not result.ran or (result.exit_code != 0 and info.version is None):
        why = result.error or result.first_line or f"exit status {result.exit_code}"
        verb = "is present but does not start" if not result.ran else "exits with an error"
        return replace(base, state=HealthState.PROBE_FAILED,
                       reason=f"{os.path.basename(request.path)} {verb}: {why}")
    features: tuple[str, ...] = ()
    restrictions: tuple[tuple[str, str], ...] = ()
    negotiated = False
    incompatible = ""
    negotiator = NEGOTIATORS.get(request.tool_id)
    if request.negotiate and negotiator is not None and info.version is not None:
        outcome = negotiator(request.path, run, cancel)
        features, restrictions, incompatible = outcome.features, outcome.restrictions, outcome.incompatible
        negotiated = outcome.done
        diagnostics.extend(outcome.diagnostics)
    compat, reason, rule_restrictions = policy.evaluate(request.tool_id, info.version)
    restrictions = restrictions + tuple(rule_restrictions)
    state = HealthState.AVAILABLE
    if info.version is None:
        state = HealthState.UNKNOWN
        diagnostics.append(f"Output was not recognised as {request.tool_id} version text.")
    if incompatible:
        compat, reason, state = Compat.INCOMPATIBLE, incompatible, HealthState.INCOMPATIBLE
    elif compat is Compat.INCOMPATIBLE:
        state = HealthState.INCOMPATIBLE
    elif request.missing_companions:
        compat = Compat.MISSING_DEPENDENCY
        reason = "Missing: " + ", ".join(request.missing_companions)
        state = HealthState.LIMITED
    elif compat is Compat.LIMITED or restrictions:
        state = HealthState.LIMITED
        if compat is not Compat.LIMITED:
            compat = Compat.LIMITED
            reason = "; ".join(text for _, text in restrictions)
    if result.truncated:
        diagnostics.append("The tool printed more output than ForgeM keeps; the rest was discarded.")
    return replace(base, state=state, compat=compat, reason=reason, restrictions=restrictions, features=features,
                   negotiated=negotiated, diagnostics=tuple(diagnostics))


# ------------------------------------------------------------------ service
def environment_fingerprint(env: dict | None = None) -> str:
    """Hash of the variables that decide which libraries and programs a tool loads (never logged)."""
    source = os.environ if env is None else env
    names = ("PATH", "PATHEXT", "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "DYLD_FALLBACK_LIBRARY_PATH")
    blob = "\0".join(f"{name}={source.get(name, '')}" for name in names)
    return hashlib.sha256(blob.encode("utf-8", "replace")).hexdigest()[:16]


class Ticket:
    """One requested inspection.  Several callers may share it; the probe is cancelled when the
    last one releases it, or when it is superseded by a request for another executable."""

    def __init__(self, key: tuple, request: ToolRequest, generation: int) -> None:
        self.key, self.request, self.generation = key, request, generation
        self.cancel = threading.Event()
        self.done = threading.Event()
        self.result: ToolHealth | None = None
        self.obsolete = False
        self.subscribers = 1
        self.callbacks: list[Callable[[ToolHealth], None]] = []
        self.identity = FileIdentity()

    def wait(self, timeout: float | None = None) -> ToolHealth | None:
        """The result, or ``None`` if cancelled, superseded or not finished in time."""
        self.done.wait(timeout)
        return self.result


class HealthService:
    def __init__(self, workers: int = WORKERS, runner: Runner | None = None, policy: CompatPolicy = DEFAULT_POLICY,
                 soft_ttl: float = SOFT_TTL, max_age: float = MAX_AGE, failure_ttl: float = FAILURE_TTL,
                 monotonic: Callable[[], float] = time.monotonic, clock: Callable[[], float] = time.time,
                 cache_limit: int = CACHE_LIMIT) -> None:
        self.workers, self.policy, self.runner = workers, policy, runner
        self.cache_limit = max(1, cache_limit)
        self.soft_ttl, self.max_age, self.failure_ttl = soft_ttl, max_age, failure_ttl
        self._monotonic, self._clock = monotonic, clock
        self._lock = threading.RLock()
        self._cache: dict[tuple, tuple[ToolHealth, float]] = {}
        self._inflight: dict[tuple, Ticket] = {}
        self._latest: dict[str, tuple] = {}
        self._generation: dict[str, int] = {}
        self._queue: queue.Queue = queue.Queue()
        self._threads: list[threading.Thread] = []
        self._closed = False
        self.probe_count = 0
        self.process_count = 0

    def _key(self, request: ToolRequest) -> tuple:
        negotiate = request.negotiate and request.tool_id in NEGOTIATORS
        return (request.tool_id, request.path, negotiate, tuple(sorted(request.missing_companions)),
                environment_fingerprint())

    def _counting(self) -> Runner:
        inner = self.runner or run_probe

        def run(argv, timeout=VERSION_TIMEOUT, cancel=None):
            with self._lock:
                self.process_count += 1
            return inner(argv, timeout, cancel=cancel)
        return run

    def _usable(self, key: tuple, now: float, force: bool) -> ToolHealth | None:
        entry = self._cache.get(key)
        if entry is None or force:
            return None
        health, stamp = entry
        age = now - stamp
        if health.path and identity_of(health.path) != health.identity:
            return None
        ttl = self.soft_ttl if health.usable else self.failure_ttl
        return health if age < ttl else None

    def request(self, request: ToolRequest, force: bool = False,
                on_done: Callable[[ToolHealth], None] | None = None) -> Ticket:
        """Start (or join) an inspection.  Returns immediately; never blocks on the tool."""
        with self._lock:
            key = self._key(request)
            if self._closed:
                ticket = Ticket(key, request, 0)
                ticket.done.set()
                return ticket
            previous = self._latest.get(request.tool_id)
            if previous is not None and previous != key:
                self._generation[request.tool_id] = self._generation.get(request.tool_id, 0) + 1
                self._supersede(previous)
            self._latest[request.tool_id] = key
            cached = self._usable(key, self._monotonic(), force)
            if cached is not None:
                ticket = Ticket(key, request, self._generation.get(request.tool_id, 0))
                ticket.result = cached
                ticket.done.set()
                subscribers = [on_done] if on_done else []
            else:
                running = self._inflight.get(key)
                if running is not None and not running.obsolete and not running.cancel.is_set():
                    running.subscribers += 1
                    if on_done:
                        running.callbacks.append(on_done)
                    return running
                if force:
                    self._cache.pop(key, None)
                ticket = Ticket(key, request, self._generation.get(request.tool_id, 0))
                if on_done:
                    ticket.callbacks.append(on_done)
                self._inflight[key] = ticket
                self._ensure_workers()
                self._queue.put(ticket)
                return ticket
        for callback in subscribers:
            self._call(callback, cached)
        return ticket

    def _supersede(self, key: tuple) -> None:
        ticket = self._inflight.pop(key, None)
        if ticket is not None:
            ticket.obsolete = True
            ticket.cancel.set()

    def release(self, ticket: Ticket) -> None:
        """Drop one interest in ``ticket``; the probe is killed when nobody is left."""
        with self._lock:
            ticket.subscribers -= 1
            if ticket.subscribers <= 0 and not ticket.done.is_set():
                ticket.cancel.set()
                ticket.obsolete = True
                if self._inflight.get(ticket.key) is ticket:
                    del self._inflight[ticket.key]

    def _ensure_workers(self) -> None:
        self._threads = [t for t in self._threads if t.is_alive()]
        if len(self._threads) < self.workers:
            thread = threading.Thread(target=self._worker, daemon=True, name="forgem-health")
            self._threads.append(thread)
            thread.start()

    def _worker(self) -> None:
        while True:
            ticket = self._queue.get()
            if ticket is None:
                return
            self._execute(ticket)

    def _call(self, callback, health) -> None:
        try:
            callback(health)
        except Exception:
            pass

    def _execute(self, ticket: Ticket) -> None:
        health = None
        if not (ticket.cancel.is_set() or ticket.obsolete):
            with self._lock:
                self.probe_count += 1
            try:
                health = inspect_tool(ticket.request, self._counting(), ticket.cancel, self.policy, self._clock)
            except Exception as exc:
                health = ToolHealth(ticket.request.tool_id, HealthState.PROBE_FAILED, ticket.request.path,
                                    ticket.request.source, reason=f"The health check failed internally: {exc}",
                                    checked_at=self._clock())
        callbacks: list = []
        with self._lock:
            discard = (health is None or ticket.cancel.is_set() or ticket.obsolete or self._closed
                       or ticket.generation != self._generation.get(ticket.request.tool_id, 0)
                       or health.outcome == ProbeOutcome.CANCELLED.value)
            if self._inflight.get(ticket.key) is ticket:
                del self._inflight[ticket.key]
            if not discard:
                ticket.result = health
                self._cache[ticket.key] = (health, self._monotonic())
                self._trim()
                callbacks = list(ticket.callbacks)
        ticket.done.set()
        for callback in callbacks:
            self._call(callback, health)

    def _trim(self) -> None:
        excess = len(self._cache) - self.cache_limit
        if excess > 0:
            for key in sorted(self._cache, key=lambda item: self._cache[item][1])[:excess]:
                del self._cache[key]

    def lookup(self, tool_id: str, path: str) -> ToolHealth | None:
        """The last answer for exactly this tool and path, without running anything.

        Past ``max_age`` the answer is returned as ``STALE`` (fail closed); a replaced
        executable or a changed environment gives ``None``."""
        with self._lock:
            fingerprint = environment_fingerprint()
            entries = [entry for key, entry in self._cache.items()
                       if key[0] == tool_id and key[1] == path and key[-1] == fingerprint]
            if not entries:
                return None
            health, stamp = max(entries, key=lambda entry: (entry[0].negotiated, entry[1]))
            if path and identity_of(path) != health.identity:
                return None
            if self._monotonic() - stamp > self.max_age:
                return replace(health, state=HealthState.STALE,
                               reason="The last check is too old to rely on; refresh to check again.")
            return health

    def needs_refresh(self, tool_id: str, path: str) -> bool:
        with self._lock:
            key = self._key(ToolRequest(tool_id, path, negotiate=True))
            if any(k[:2] == key[:2] for k in self._inflight):
                return False
            return not any(self._usable(k, self._monotonic(), False) is not None
                           for k in list(self._cache) if k[:2] == key[:2] and k[-1] == key[-1])

    def invalidate(self, tool_id: str | None = None) -> None:
        """Forget cached answers (and cancel running checks) for one tool or all."""
        with self._lock:
            for key in [k for k in list(self._cache) if tool_id is None or k[0] == tool_id]:
                del self._cache[key]
            for key in [k for k in list(self._inflight) if tool_id is None or k[0] == tool_id]:
                self._supersede(key)
            for name in ([tool_id] if tool_id else list(self._generation) + list(self._latest)):
                self._generation[name] = self._generation.get(name, 0) + 1
                self._latest.pop(name, None)

    def shutdown(self, wait: bool = False, timeout: float = 5.0) -> None:
        """Cancel every running check (killing probe process trees); stop accepting work."""
        with self._lock:
            self._closed = True
            tickets = list(self._inflight.values())
            self._inflight.clear()
            for ticket in tickets:
                ticket.obsolete = True
                ticket.cancel.set()
            threads = list(self._threads)
        for _ in threads:
            self._queue.put(None)
        if wait:
            deadline = time.monotonic() + timeout
            for thread in threads:
                thread.join(max(0.0, deadline - time.monotonic()))


_default: HealthService | None = None
_default_lock = threading.Lock()


def default_service() -> HealthService:
    """The process-wide service shared by the GUI, the CLI and the engine adapters."""
    global _default
    with _default_lock:
        if _default is None or _default._closed:
            _default = HealthService()
        return _default


def installed_version(tool_id: str, path: str, timeout: float = 30.0) -> str:
    """The parsed version through the shared service (cached; blocks the calling thread)."""
    if not path:
        return ""
    ticket = default_service().request(ToolRequest(tool_id, path, timeout=timeout))
    found = ticket.wait(timeout + FEATURE_TIMEOUT + 5)
    return found.version_text if found is not None else ""


def reset_default_service(shutdown: bool = True) -> None:
    global _default
    with _default_lock:
        service, _default = _default, None
    if service is not None and shutdown:
        service.shutdown(wait=True)


def _stop_default() -> None:
    service = _default
    if service is not None:
        service.shutdown(wait=False)


atexit.register(_stop_default)


def request_for(tc, tool_id: str, spec_attr: str, negotiate: bool = True, companions: tuple[str, ...] = (),
                version_args: tuple[str, ...] = ("--version",)) -> ToolRequest:
    """Build a :class:`ToolRequest` from a detected :class:`~forgem.core.toolchain.Toolchain`."""
    path = getattr(tc, spec_attr, "") or ""
    found = getattr(tc, "resolutions", {}).get(spec_attr)
    missing = tuple(tc.prefix + name for name in companions if not getattr(tc, name, ""))
    return ToolRequest(tool_id, path, found.source if found else "", found.problem if found else "",
                       found.alternatives if found else (), missing, negotiate, version_args)


def toolchain_requests(tc, negotiate: bool = True, ids: tuple[str, ...] | None = None) -> list[ToolRequest]:
    """One :class:`ToolRequest` per registered tool of :data:`forgem.core.tools.TOOLS` (or ``ids``)."""
    from forgem.core import tools
    return [request_for(tc, spec.id, spec.attr, negotiate, spec.companions, spec.version_args)
            for spec in tools.TOOLS if ids is None or spec.id in ids]


def refresh_toolchain(tc, service: HealthService | None = None, force: bool = False,
                      on_done: Callable[[ToolHealth], None] | None = None,
                      ids: tuple[str, ...] | None = None) -> list[Ticket]:
    """Start (never wait for) a check of every detected tool; missing tools are answered at once."""
    service = service or default_service()
    return [service.request(request, force=force, on_done=on_done) for request in toolchain_requests(tc, ids=ids)]


def toolchain_health(tc, service: HealthService | None = None) -> dict[str, ToolHealth]:
    """The cached answers for ``tc`` without running anything (missing entries are absent)."""
    service = service or default_service()
    found = {}
    for request in toolchain_requests(tc):
        health = service.lookup(request.tool_id, request.path) if request.path else None
        if health is not None:
            found[request.tool_id] = health
    return found


def check_toolchain(tc, service: HealthService | None = None, force: bool = False,
                    ids: tuple[str, ...] | None = None) -> dict[str, ToolHealth]:
    """Check the tools and wait for the answers (CLI and worker threads only, never the GUI thread).

    Every probe is bounded, so this returns within about ``VERSION_TIMEOUT + FEATURE_TIMEOUT``
    per busy worker; an answer that did not arrive is reported as ``UNKNOWN``."""
    service = service or default_service()
    requests = toolchain_requests(tc, ids=ids)
    tickets = [(request, service.request(request, force=force)) for request in requests]
    deadline = time.monotonic() + len(requests) * (VERSION_TIMEOUT + FEATURE_TIMEOUT) / max(1, service.workers) + 10
    found = {}
    for request, ticket in tickets:
        answer = ticket.wait(max(0.0, deadline - time.monotonic()))
        found[request.tool_id] = answer or ToolHealth(request.tool_id, HealthState.UNKNOWN, request.path,
                                                      request.source, reason="The check did not finish.")
    return found
