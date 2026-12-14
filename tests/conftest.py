"""Shared test fixtures.

Nothing here needs hardware or a real toolchain:

* every test gets its own empty ForgeM config folder (``FORGEM_CONFIG_DIR``),
  so the person's real settings, packs and devices are never touched;
* ``fake_toolchain`` puts copies of ``fixtures/fake_tool.py`` named
  ``arm-none-eabi-gcc``, ``...-objcopy``, ``...-size``, ``openocd`` and
  ``pyocd`` into a temporary ``bin`` folder and returns a matching
  :class:`~forgem.core.toolchain.Toolchain`;
* ``fake_gdb`` is the path of the scripted GDB/MI stand-in.
"""

from __future__ import annotations

import gc
import os
import shutil
import stat
import subprocess
import sys
import time

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtTest import QTest

QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)


APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURES = os.path.join(APP_DIR, "tests", "fixtures")
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from forgem.core.toolchain import Toolchain  # noqa: E402

FAKE_TOOLS = ["arm-none-eabi-gcc", "arm-none-eabi-g++", "arm-none-eabi-objcopy",
              "arm-none-eabi-size", "openocd", "pyocd"]


def wait_for_gui(app, condition, timeout=10):
    deadline = time.perf_counter() + timeout
    while not condition() and time.perf_counter() < deadline:
        app.processEvents()
        QTest.qWait(5)
    assert condition(), "the GUI did not publish the expected result"


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    """A private, empty config folder for every test."""
    cfg = tmp_path / "forgem-config"
    cfg.mkdir()
    monkeypatch.setenv("FORGEM_CONFIG_DIR", str(cfg))
    return cfg


@pytest.fixture(autouse=True)
def collect_widgets_between_tests():
    """Free the widgets a test left behind here, between tests, rather than at a random
    moment inside the next test while Qt is walking every widget (a font or style
    broadcast); a collection there was seen to crash the interpreter."""
    yield
    if QCoreApplication.instance() is not None:
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    gc.collect()


@pytest.fixture(autouse=True)
def isolated_health_service():
    """The process-wide health service caches probe answers by executable identity, so a
    test that probed ``sys.executable`` as QEMU decided what a later test saw (the result
    depended on test order). Every test starts without it; its checks are cancelled after."""
    from forgem.core import health
    health.reset_default_service()
    yield
    health.reset_default_service()


@pytest.fixture(scope="session", autouse=True)
def private_temp_folder(tmp_path_factory):
    """Temporary folders the code under test creates (Renode work folders, check
    builds) go under pytest's own temp tree instead of piling up in /tmp."""
    import tempfile
    previous = tempfile.tempdir
    tempfile.tempdir = str(tmp_path_factory.mktemp("systmp"))
    yield
    tempfile.tempdir = previous


@pytest.fixture(scope="session", autouse=True)
def delete_leftover_windows_at_session_end():
    """Tests leave parentless dialogs alive (the application never does: it parents
    them and calls ``deleteLater``). Left to interpreter shutdown, PySide6 6.12's own
    cleanup crashed deleting them (segfault after every test had passed), so they are
    deleted here while QApplication exists, after detection threads have finished."""
    yield
    if QCoreApplication.instance() is None:
        return
    from PySide6.QtWidgets import QApplication
    from forgem.ui.tool_manager import DetectWorker
    DetectWorker.wait_all()
    for widget in QApplication.topLevelWidgets():
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    gc.collect()


def _executable_copy(src: str, dest: str) -> None:
    """Make ``dest`` a runnable tool that executes ``src`` with *this* Python.

    A tiny shell wrapper is used instead of a ``#!`` line because the Python
    path may contain spaces, which a shebang cannot handle.  The script copy
    keeps the tool's name, so ``fake_tool.py`` can tell which tool it plays.
    """
    impl_dir = os.path.join(os.path.dirname(dest), ".impl")
    os.makedirs(impl_dir, exist_ok=True)
    impl = os.path.join(impl_dir, os.path.basename(dest))
    shutil.copyfile(src, impl)
    q = lambda s: "'" + s.replace("'", "'\\''") + "'"  # noqa: E731
    with open(dest, "w", encoding="utf-8") as fh:
        fh.write(f"#!/bin/sh\nexec {q(sys.executable)} {q(impl)} \"$@\"\n")
    os.chmod(dest, os.stat(dest).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def posix_process_state(pid: int) -> str | None:
    """The one-letter process state (``Z`` for a zombie), or None when there is no such process.

    Reads ``/proc`` on Linux and asks ``ps`` elsewhere (macOS has no ``/proc``),
    so a liveness check never passes just because ``/proc`` is missing.
    """
    if sys.platform.startswith("linux"):
        try:
            with open(f"/proc/{pid}/status", encoding="utf-8") as fh:
                status = fh.read()
        except (FileNotFoundError, ProcessLookupError):     # ESRCH while the process is exiting
            return None
        return status.split("\nState:\t", 1)[1][:1]
    result = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
    return result.stdout.strip()[:1] or None


def process_gone(pid: int, wait: float = 5.0) -> bool:
    """True once ``pid`` has exited (a zombie counts as exited) within ``wait`` seconds."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle.restype = wintypes.BOOL
        handle = kernel.OpenProcess(0x00100000, False, pid)
        if not handle:
            error = ctypes.get_last_error()
            if error == 87:
                return True
            raise ctypes.WinError(error)
        try:
            result = kernel.WaitForSingleObject(handle, int(wait * 1000))
            if result == 0xFFFFFFFF:
                raise ctypes.WinError(ctypes.get_last_error())
            return result == 0
        finally:
            kernel.CloseHandle(handle)
    end = time.monotonic() + wait
    while True:
        if posix_process_state(pid) in (None, "Z"):
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(0.02)


@pytest.fixture
def fake_bin(tmp_path):
    """Folder holding the fake tools."""
    if os.name == "nt":
        pytest.skip("the fake tools are POSIX shell wrappers")
    bin_dir = tmp_path / "fakebin"
    bin_dir.mkdir()
    for name in FAKE_TOOLS:
        _executable_copy(os.path.join(FIXTURES, "fake_tool.py"), str(bin_dir / name))
    _executable_copy(os.path.join(FIXTURES, "fake_gdb.py"), str(bin_dir / "arm-none-eabi-gdb"))
    return bin_dir


@pytest.fixture
def tool_log(tmp_path, monkeypatch):
    """File the fake tools append their command lines to (one JSON list per line)."""
    log = tmp_path / "tool-log.jsonl"
    monkeypatch.setenv("FAKE_TOOL_LOG", str(log))
    return log


@pytest.fixture
def fake_toolchain(fake_bin, tool_log):
    d = str(fake_bin)
    return Toolchain(
        gcc=os.path.join(d, "arm-none-eabi-gcc"), gxx=os.path.join(d, "arm-none-eabi-g++"),
        objcopy=os.path.join(d, "arm-none-eabi-objcopy"), size=os.path.join(d, "arm-none-eabi-size"),
        gdb=os.path.join(d, "arm-none-eabi-gdb"), openocd=os.path.join(d, "openocd"),
        pyocd=os.path.join(d, "pyocd"),
    )


@pytest.fixture
def fake_gdb(fake_bin):
    return str(fake_bin / "arm-none-eabi-gdb")


def read_log(log) -> list[list[str]]:
    import json
    if not os.path.exists(log):
        return []
    with open(log, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def available_capability(capability):
    """Test-only: a status reporting ``capability`` available, for scripted sessions."""
    from forgem.engines.capabilities import SUPPORTED, CapabilityDescriptor, CapabilityStatus

    return CapabilityStatus(CapabilityDescriptor(capability.value, f"test-only {capability.value}"),
                            SUPPORTED, SUPPORTED, SUPPORTED)


def checked_mi(controller):
    """Test-only: the panels' :class:`CheckedDebugger` over a scripted controller.

    Every capability reports available, so the scripted panel tests exercise the views; catalog
    refusals are covered against a real :class:`DebugSession` in ``test_mi_catalog.py``."""
    from forgem.engines.debugger import CheckedDebugger

    return CheckedDebugger(controller, available_capability, lambda deliver: deliver())
