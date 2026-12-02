"""Ports handed out to simulator sessions in this process.

``free_port`` checks that nothing listens on a port, but two sessions planned
one after the other could both be given the same free port before either
process binds it.  A session reserves its ports for its lifetime and
:func:`forgem.core.simulator.free_port` skips reserved ones.
"""

from __future__ import annotations

import threading

_lock = threading.Lock()
_reserved: dict[int, int] = {}


def reserve(*ports: int) -> None:
    with _lock:
        for port in ports:
            if port:
                _reserved[port] = _reserved.get(port, 0) + 1


def release(*ports: int) -> None:
    with _lock:
        for port in ports:
            count = _reserved.get(port, 0)
            if count <= 1:
                _reserved.pop(port, None)
            else:
                _reserved[port] = count - 1


def is_reserved(port: int) -> bool:
    with _lock:
        return port in _reserved


def reserved() -> frozenset[int]:
    with _lock:
        return frozenset(_reserved)
