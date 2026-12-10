"""Typed services and immutable, evidence-free availability snapshots."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import re
from typing import Generic, Protocol, TypeVar, runtime_checkable

from forgem.engines.contracts import EngineIdentity, OPERATION_PROTOCOLS

Service = TypeVar("Service")


class Availability(str, Enum):
    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    UNAVAILABLE = "unavailable"
    TEMPORARY = "temporarily-unavailable"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Fact:
    state: Availability
    reason: str

    def __post_init__(self) -> None:
        if not isinstance(self.state, Availability) or not self.reason.strip():
            raise ValueError("availability needs a valid state and an explanation")

    @property
    def available(self) -> bool:
        return self.state is Availability.SUPPORTED


SUPPORTED = Fact(Availability.SUPPORTED, "Implemented by this provider.")
UNKNOWN = Fact(Availability.UNKNOWN, "Not queried or not established.")


@dataclass(frozen=True)
class CapabilityContext:
    toolchain: object = None
    project: object = None
    target: object = None
    state: str | None = None
    plan: object = None
    environment: Fact = UNKNOWN
    target_availability: Fact = UNKNOWN
    temporary_reason: str = ""
    health: tuple = ()

    def health_for(self, tool_id: str, path: str = ""):
        """The supplied :class:`~forgem.core.health.ToolHealth` for ``tool_id`` (and ``path``, when given)."""
        return next((item for item in self.health
                     if item.tool_id == tool_id and (not path or not item.path or item.path == path)), None)


@dataclass(frozen=True)
class CapabilityDescriptor:
    id: str
    label: str
    engine: Fact = SUPPORTED
    adapter: Fact = SUPPORTED
    needs_environment: bool = True
    needs_target: bool = True
    states: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[a-z][a-z0-9._:-]*", self.id) or not self.label.strip():
            raise ValueError("a capability needs a stable identifier and label")
        if not isinstance(self.states, frozenset) or any(not isinstance(state, str) for state in self.states):
            raise ValueError("capability states must be an immutable set of names")
        if self.adapter.available and self.engine.state is Availability.UNSUPPORTED:
            raise ValueError("an adapter cannot support an engine's unsupported capability")


@dataclass(frozen=True)
class CapabilityBinding(Generic[Service]):
    descriptor: CapabilityDescriptor
    protocol: type[Service] | None = None
    service: Service | None = None
    target: Fact = SUPPORTED
    environment: Fact | None = None

    def __post_init__(self) -> None:
        expected = OPERATION_PROTOCOLS.get(self.descriptor.id)
        if self.descriptor.adapter.available and expected is not None and self.protocol is not expected:
            raise TypeError(f"{self.descriptor.id} requires its {expected.__name__} operation contract")
        if self.protocol is None:
            if self.service is not None:
                raise ValueError("a service requires an operational protocol")
            return
        if not getattr(self.protocol, "_is_runtime_protocol", False):
            raise TypeError("capability protocols must be runtime-checkable")
        if not self.descriptor.adapter.available:
            if self.service is not None:
                raise ValueError("an unavailable adapter cannot bind an operational service")
            return
        if self.service is None or not isinstance(self.service, self.protocol):
            raise TypeError(f"{self.descriptor.id}: service does not implement {self.protocol.__name__}")
        for base in self.protocol.__mro__:
            for name, member in vars(base).items():
                if not name.startswith("_") and callable(member) and not callable(getattr(self.service, name, None)):
                    raise TypeError(f"{self.descriptor.id}: {name} must be callable")


@dataclass(frozen=True)
class CapabilityStatus:
    descriptor: CapabilityDescriptor
    environment: Fact
    target: Fact
    session: Fact

    @property
    def facts(self) -> tuple[Fact, ...]:
        return self.descriptor.engine, self.descriptor.adapter, self.environment, self.target, self.session

    @property
    def available(self) -> bool:
        return all(fact.available for fact in self.facts)

    @property
    def reason(self) -> str:
        return "; ".join(dict.fromkeys(fact.reason for fact in self.facts if not fact.available)) or (
            "Available through this adapter; runtime requests can still fail. Not verification evidence.")

    def require(self) -> None:
        if not self.available:
            raise CapabilityUnavailable(f"{self.descriptor.label}: {self.reason}")


class CapabilityUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class CapabilityCatalog:
    bindings: tuple[CapabilityBinding, ...]
    context: CapabilityContext = CapabilityContext()

    def __post_init__(self) -> None:
        if not isinstance(self.bindings, tuple):
            raise TypeError("capability bindings must be an immutable tuple")
        identifiers = [entry.descriptor.id for entry in self.bindings]
        if len(set(identifiers)) != len(identifiers):
            raise ValueError("duplicate capability identifiers")

    def status(self, identifier: str) -> CapabilityStatus:
        entry = next((item for item in self.bindings if item.descriptor.id == identifier), None)
        if entry is None:
            descriptor = CapabilityDescriptor(
                identifier, identifier, engine=UNKNOWN,
                adapter=Fact(Availability.UNSUPPORTED, "No ForgeM adapter capability is registered."))
        else:
            descriptor = entry.descriptor
        environment = self.context.environment if descriptor.needs_environment else SUPPORTED
        if entry is not None and entry.environment is not None:
            environment = entry.environment
        target = self.context.target_availability if descriptor.needs_target else SUPPORTED
        if entry is not None and not entry.target.available:
            target = entry.target
        session = SUPPORTED
        if descriptor.states:
            if self.context.state is None:
                session = Fact(Availability.UNKNOWN, "Start a session to establish runtime availability.")
            elif self.context.state not in descriptor.states:
                session = Fact(Availability.TEMPORARY,
                               f"Unavailable in {self.context.state}; requires {', '.join(sorted(descriptor.states))}.")
        if self.context.temporary_reason:
            session = Fact(Availability.TEMPORARY, self.context.temporary_reason)
        return CapabilityStatus(descriptor, environment, target, session)

    def statuses(self) -> tuple[CapabilityStatus, ...]:
        return tuple(self.status(entry.descriptor.id) for entry in self.bindings)

    def require(self, identifier: str, protocol: type[Service]) -> Service:
        self.status(identifier).require()
        entry = next(item for item in self.bindings if item.descriptor.id == identifier)
        if entry.protocol is not protocol or entry.service is None:
            raise CapabilityUnavailable(f"{identifier} has no service for {protocol.__name__}")
        return entry.service


@runtime_checkable
class CapabilityProvider(EngineIdentity, Protocol):
    def capability_catalog(self, context: CapabilityContext = CapabilityContext()) -> CapabilityCatalog: ...
