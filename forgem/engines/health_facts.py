"""Installed-tool health expressed as capability facts.

Health answers "does this executable answer, which version, which features did it report".
It says nothing about a target, a session or end-to-end verification, so it only ever feeds
the *environment* fact of a capability.  Anything that is not a fresh, positive answer fails
closed: ``STALE``, ``CHECKING``, ``UNKNOWN`` and ``NOT_CHECKED`` never make a capability
available.
"""

from __future__ import annotations

from forgem.core.health import COMPAT_TEXT, Compat, HealthState, ToolHealth
from forgem.engines.capabilities import Availability, Fact

NOT_CHECKED_TEXT = "Executable found; health not checked and installed-build features not negotiated yet."

_UNAVAILABLE = frozenset({HealthState.MISSING, HealthState.INCOMPATIBLE, HealthState.UNRESPONSIVE,
                          HealthState.PROBE_FAILED})
_PENDING = frozenset({HealthState.NOT_CHECKED, HealthState.CHECKING, HealthState.UNKNOWN})


def _describe(health: ToolHealth) -> str:
    version = f" {health.version_text}" if health.version_text else ""
    compat = COMPAT_TEXT.get(health.compat, health.compat.value).lower()
    negotiated = "features negotiated" if health.negotiated else "features not negotiated"
    return f"Version{version} answered ({compat}; {negotiated}). Not verification evidence."


def environment_fact(health: ToolHealth | None, display_name: str, found: bool = True) -> Fact:
    """The environment fact for an engine whose executable has ``health``.

    With no health answer yet the executable's presence alone is reported, as before."""
    if health is None:
        return (Fact(Availability.SUPPORTED, NOT_CHECKED_TEXT) if found else
                Fact(Availability.UNAVAILABLE, f"Configure {display_name} in Settings or Tool Manager."))
    reason = health.reason.strip()
    if health.state in _UNAVAILABLE:
        return Fact(Availability.UNAVAILABLE, f"{display_name}: {reason or health.state.value}.")
    if health.state is HealthState.STALE:
        return Fact(Availability.TEMPORARY, f"{display_name}: {reason or 'the last check is too old'}")
    if health.state in _PENDING:
        why = reason or ("A check is running." if health.state is HealthState.CHECKING else
                         "Its health has not been established.")
        return Fact(Availability.UNKNOWN, f"{display_name}: {why}")
    text = _describe(health)
    if health.state is HealthState.LIMITED and reason:
        text = f"{text} Limitations: {reason}"
    elif health.compat in (Compat.UNKNOWN, Compat.UNRECOGNIZED):
        text = f"{text} This version is untested with ForgeM."
    return Fact(Availability.SUPPORTED, text)


def restriction_fact(health: ToolHealth | None, capability: str) -> Fact | None:
    """An ``UNAVAILABLE`` fact when negotiation restricted ``capability``; otherwise ``None``."""
    if health is None:
        return None
    why = health.restriction(capability)
    return Fact(Availability.UNAVAILABLE, f"Installed build: {why}") if why else None


def debugger_override(health: ToolHealth | None) -> Fact | None:
    """Inside a session the running GDB is the stronger evidence, so only a definitive
    property of the binary (wrong architecture) overrides it."""
    if health is not None and health.state is HealthState.INCOMPATIBLE:
        return Fact(Availability.UNAVAILABLE, f"GDB: {health.reason or 'incompatible build'}")
    return None
