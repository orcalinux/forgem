"""EVT-01 architecture checks for ``forgem.core.events`` (ADR 0001 and ADR 0003).

The event core is shared by the GUI, the CLI, tests and future in-process producers, so it must
stay Qt-free and filesystem-free.  These checks reuse the import scanner of
``test_architecture.py`` and live in their own file so the existing architecture verification
records stay unchanged.
"""

from test_architecture import ROOT, _imports, _modules

EVENT_CORE_ALLOWED = {"forgem.core.events", "forgem.core.events.clocks", "forgem.core.events.model",
                      "forgem.core.events.streams", "forgem.core.records"}
EVENT_CORE_FORBIDDEN = {"os", "io", "pathlib", "shutil", "tempfile", "pickle", "marshal", "shelve",
                        "subprocess", "socket", "importlib", "ctypes", "multiprocessing"}


def test_event_core_is_self_contained_and_touches_no_filesystem():
    """EVT-01 (EVT-AC1, AC13): the event core imports only itself and the ADR 0011 privacy
    categories, opens no files, loads no plugins and never deserializes with pickle."""
    offenders = []
    for module, path in _modules():
        if not module.startswith("forgem.core.events"):
            continue
        for imp, _ in _imports(path):
            if imp.startswith("forgem") and imp not in EVENT_CORE_ALLOWED:
                offenders.append((module, imp))
            if imp.split(".")[0] in EVENT_CORE_FORBIDDEN:
                offenders.append((module, imp))
        source = path.read_text(encoding="utf-8")
        for call in ("open(", "eval(", "exec(", "__import__("):
            if call in source:
                offenders.append((module, call))
    assert not offenders, offenders


def test_event_core_imports_and_runs_without_qt():
    """EVT-AC1: a subprocess that refuses every Qt import can still build and route events."""
    import subprocess
    import sys

    script = r'''
import sys
class Block:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in ("PySide6", "shiboken6", "PyQt5", "PyQt6"):
            raise ImportError("Qt is blocked for this test: " + name)
        return None
sys.meta_path.insert(0, Block())
from forgem.core.events import (Clock, ConsumerPolicy, Event, EventSession, PayloadSchema,
    Producer, Provenance, Shape, Source, StreamDescriptor)
descriptor = StreamDescriptor("s", "headless", Source("fixture", "arch-test"), Producer("forgem.test", 1),
    Shape.EVENT, "test", PayloadSchema("test.item", 1), Clock("host-monotonic", "test", "ns"),
    Provenance("fixture", "test-authored, deterministic", represents="observed"))
with EventSession("headless") as session:
    writer = session.open_stream(descriptor)
    sub = session.subscribe(["s"], ConsumerPolicy.LOSSLESS)
    assert writer.write(Event(0, "test.tick", b"\x00", t=1)).accepted
    assert sub.get(timeout=1).item.payload == b"\x00"
    writer.close()
assert not [m for m in sys.modules if m.split(".")[0] in ("PySide6", "shiboken6")]
print("qt-free-ok")
'''
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                            timeout=60, cwd=str(ROOT.parent))
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "qt-free-ok"
