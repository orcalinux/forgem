"""Process-tree supervision after a real ForgeM owner process is killed."""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import textwrap
import time

import pytest

from conftest import process_gone

ENGINE = textwrap.dedent("""
    import json, os, subprocess, sys, time
    from pathlib import Path

    helper_code = '''
    import os, signal, socket, time
    if os.name == "posix":
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        print(listener.getsockname()[1], flush=True)
        time.sleep(45)
    '''
    helper = subprocess.Popen([sys.executable, "-c", helper_code],
                              stdout=subprocess.PIPE, text=True)
    with helper.stdout:
        port = int(helper.stdout.readline())
    print("listening", flush=True)
    Path(sys.argv[1]).write_text(json.dumps([os.getpid(), helper.pid, port]))
    crash = Path(sys.argv[2])
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        if crash.exists():
            sys.exit(7)
        time.sleep(0.02)
""")

OWNER = textwrap.dedent("""
    import json, sys, time
    from pathlib import Path
    from forgem.core.simulator import SimPlan
    from forgem.engines.session import SimulationSession, SessionState

    engine_script, details, crash, ready, exited = map(Path, sys.argv[1:])
    argv = [sys.executable, str(engine_script), str(details), str(crash)]
    with SimulationSession("test") as session:
        session.use_plan(SimPlan(argv, "test", "test", "test", {}, "listening", ""))
        assert session.start(10), session.failure
        ready.write_text(str(session.pid))
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            if session.state is SessionState.FAILED and not exited.exists():
                exited.write_text(json.dumps(session.exit_code))
            time.sleep(0.02)
""")


def _read_ready(path, owner):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and owner.poll() is None:
        if path.exists():
            try:
                return json.loads(path.read_text())
            except json.JSONDecodeError:
                pass
        time.sleep(0.02)
    pytest.fail(f"Owner did not publish {path.name}, return code: {owner.poll()}")


PROBED_TOOL = textwrap.dedent("""
    import json, os, subprocess, sys, time
    from pathlib import Path

    helper = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(60)"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    Path(sys.argv[1]).write_text(json.dumps([os.getpid(), helper.pid]))
    time.sleep(60)
""")

PROBE_OWNER = textwrap.dedent("""
    import sys
    from forgem.core.probe import run_probe

    tool, details = sys.argv[1:]
    run_probe([sys.executable, "-I", tool, details], timeout=60)
""")


def test_killing_owner_during_a_version_probe_removes_the_probed_tool_tree(tmp_path):
    tool = tmp_path / "hanging-tool.py"
    tool.write_text(PROBED_TOOL)
    details = tmp_path / "details"
    owner = subprocess.Popen([sys.executable, "-c", PROBE_OWNER, str(tool), str(details)])
    bystander = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(45)"])
    try:
        tool_pid, helper_pid = _read_ready(details, owner)
        assert not process_gone(tool_pid, 0) and not process_gone(helper_pid, 0)
        owner.kill()
        owner.wait(5)
        assert process_gone(tool_pid, 10), "a probed tool survived the owner's death"
        assert process_gone(helper_pid, 10), "a probed tool's helper survived the owner's death"
        assert bystander.poll() is None
    finally:
        if owner.poll() is None:
            owner.kill()
        owner.wait(5)
        bystander.terminate()
        bystander.wait(5)


@pytest.mark.parametrize("engine_exited_first", [False, True], ids=["running", "orphaned-helper"])
def test_killing_owner_removes_engine_tree_and_releases_listener(tmp_path, engine_exited_first):
    engine_script = tmp_path / "engine.py"
    engine_script.write_text(ENGINE)
    details, crash, ready, exited = (tmp_path / name for name in ("details", "crash", "ready", "exited"))
    owner = subprocess.Popen([sys.executable, "-c", OWNER, str(engine_script),
                              str(details), str(crash), str(ready), str(exited)])
    bystander = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(45)"])
    try:
        leader_pid = _read_ready(ready, owner)
        engine_pid, helper_pid, port = _read_ready(details, owner)
        assert not process_gone(engine_pid, 0) and not process_gone(helper_pid, 0)
        if engine_exited_first:
            crash.touch()
            assert _read_ready(exited, owner) == 7
            assert process_gone(engine_pid) and not process_gone(helper_pid, 0)
        owner.kill()
        owner.wait(5)
        assert process_gone(helper_pid, 10), "an owned helper survived the owner's death"
        assert process_gone(engine_pid) and process_gone(leader_pid)
        assert bystander.poll() is None
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
    finally:
        if owner.poll() is None:
            owner.terminate()
        owner.wait(5)
        bystander.terminate()
        bystander.wait(5)
