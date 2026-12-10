"""The bounded probe: no shell, capped output, killed on timeout or cancel, never raises."""

import os
import subprocess
import sys
import tempfile
import threading
import time

import pytest

from conftest import process_gone
from forgem.core.probe import ProbeOutcome, python_probe, run_probe, sanitize


def test_successful_probe_merges_streams_and_reports_exit():
    result = run_probe(python_probe("import sys; print('out'); print('err', file=sys.stderr)"))
    assert result.outcome is ProbeOutcome.OK and result.exit_code == 0 and result.ran
    assert "out" in result.output and "err" in result.output and not result.truncated


def test_nonzero_exit_is_an_outcome_not_an_exception():
    result = run_probe(python_probe("import sys; print('boom'); sys.exit(3)"))
    assert result.outcome is ProbeOutcome.EXIT_ERROR and result.exit_code == 3 and result.ran
    assert result.first_line == "boom"


def test_guarded_launcher_waits_for_permission_and_reports_spawn_errors(tmp_path):
    from forgem.engines.windows_job import guarded_command

    marker = tmp_path / "started"
    error_file = tmp_path / "startup-error"
    command = python_probe(f"from pathlib import Path; Path({str(marker)!r}).touch()")
    denied = subprocess.run(guarded_command(command, startup_error=error_file), input=b"", timeout=10)
    assert denied.returncode == 125 and not marker.exists() and not error_file.exists()
    allowed = subprocess.run(guarded_command(command, startup_error=error_file),
                             input=b"start\n", timeout=10)
    assert allowed.returncode == 0 and marker.exists() and not error_file.exists()
    missing = subprocess.run(guarded_command([str(tmp_path / "absent")], startup_error=error_file),
                             input=b"start\n", timeout=10)
    assert missing.returncode == 125 and error_file.read_text(encoding="utf-8")


def test_missing_or_empty_executable_never_raises(tmp_path):
    missing = run_probe([str(tmp_path / "no such tool")])
    assert missing.outcome is ProbeOutcome.NOT_STARTED and missing.error and not missing.ran
    assert run_probe([]).outcome is ProbeOutcome.NOT_STARTED
    assert run_probe([""]).outcome is ProbeOutcome.NOT_STARTED
    directory = run_probe([str(tmp_path)])
    assert directory.outcome is ProbeOutcome.NOT_STARTED


def test_timeout_kills_a_hanging_tool_quickly():
    started = time.monotonic()
    result = run_probe(python_probe("import time; time.sleep(60)"), timeout=0.4)
    assert result.outcome is ProbeOutcome.TIMEOUT and not result.ran
    assert time.monotonic() - started < 4


def test_cancel_stops_a_running_probe_and_a_precancelled_one_never_starts():
    cancel = threading.Event()
    threading.Timer(0.3, cancel.set).start()
    started = time.monotonic()
    result = run_probe(python_probe("import time; time.sleep(60)"), timeout=30, cancel=cancel)
    assert result.outcome is ProbeOutcome.CANCELLED and time.monotonic() - started < 4
    marker = {"ran": False}
    done = threading.Event()
    done.set()
    skipped = run_probe(python_probe("print(1)"), cancel=done)
    assert skipped.outcome is ProbeOutcome.CANCELLED and skipped.output == "" and not marker["ran"]


def test_output_is_capped_but_still_drained():
    started = time.monotonic()
    result = run_probe(python_probe("import sys; sys.stdout.write('x' * 5_000_000)"), max_bytes=2000, timeout=20)
    assert result.outcome is ProbeOutcome.OK and result.truncated
    assert len(result.output) == 2000
    assert time.monotonic() - started < 15


def test_control_characters_from_the_tool_are_removed():
    assert sanitize(b"ok\x1b[31m red\x00\x07\r\n") == "ok[31m red\n"
    result = run_probe(python_probe("import sys; sys.stdout.buffer.write(b'v1\\x1b]0;title\\x07\\xff\\n')"))
    assert "\x1b" not in result.output and "\x07" not in result.output


def test_probe_runs_in_a_neutral_folder_without_stdin_and_with_a_fixed_locale(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    code = "import os, sys; print(os.path.realpath(os.getcwd())); print(repr(sys.stdin.read())); " \
           "print(os.environ.get('LC_ALL'), os.environ.get('NO_COLOR'))"
    lines = run_probe(python_probe(code), timeout=10).output.splitlines()
    assert lines[0] == os.path.realpath(tempfile.gettempdir())
    assert lines[0] != os.path.realpath(str(tmp_path))
    assert lines[1] == "''" and lines[2] == "C 1"


def test_arguments_are_never_interpreted_by_a_shell(tmp_path):
    marker = tmp_path / "created"
    result = run_probe([sys.executable, "-I", "-c", "import sys; print(sys.argv[1])", f"; touch {marker}"])
    assert result.ran and "touch" in result.output and not marker.exists()


def test_timeout_kills_the_whole_process_tree(tmp_path):
    pid_file = tmp_path / "grandchild.pid"
    code = ("import subprocess, sys, time\n"
            "child = subprocess.Popen([sys.executable, '-I', '-c', 'import time; time.sleep(120)'])\n"
            f"open({str(pid_file)!r}, 'w').write(str(child.pid))\n"
            "time.sleep(120)\n")
    result = run_probe(python_probe(code), timeout=1.0)
    assert result.outcome is ProbeOutcome.TIMEOUT
    pid = int(pid_file.read_text())
    assert process_gone(pid), "the helper process of a timed-out probe must not survive"


@pytest.mark.parametrize("stdout", [None, "subprocess.DEVNULL"])
def test_a_helper_is_killed_after_the_leader_exits_with_or_without_its_pipe(tmp_path, stdout):
    pid_file = tmp_path / "helper.pid"
    code = ("import subprocess, sys\n"
            "helper = subprocess.Popen([sys.executable, '-I', '-c', 'import time; time.sleep(120)'], "
            f"stdout={stdout}, stderr={stdout})\n"
            f"open({str(pid_file)!r}, 'w').write(str(helper.pid))\n"
            "print('1.2.3')\n")
    started = time.monotonic()
    result = run_probe(python_probe(code), timeout=10)
    assert result.outcome is ProbeOutcome.OK and "1.2.3" in result.output
    assert time.monotonic() - started < 5, "a helper holding stdout must not stall the probe"
    assert process_gone(int(pid_file.read_text()))
