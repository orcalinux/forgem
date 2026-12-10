"""Health inspection, compatibility policy, feature negotiation and the caching service."""

import dataclasses
import sys
import threading
import time

import pytest

from forgem.core import health as hs
from forgem.core.health import (
    Compat, CompatPolicy, HealthService, HealthState, ToolRequest, VersionRule, inspect_tool,
)
from forgem.core.probe import ProbeOutcome, ProbeResult
from forgem.core.versions import parse_version

GDB_OK = ('^done,features=["frozen-varobjs","pending-breakpoints","thread-info","data-read-memory-bytes","python"]\n'
          'The target architecture is set to "armv7".\n')
GDB_VERSION = "GNU gdb (Debian 16.3-1) 16.3\nCopyright (C) 2024"
QEMU_VERSION = "xPack QEMU emulator version 9.2.4"
BOARDS = ("Supported machines are:\nnetduino2            Netduino 2 Machine\nnetduinoplus2        Netduino Plus 2\n"
          "mps2-an385           ARM MPS2 with AN385\nmps2-an386           ARM MPS2 with AN386\n"
          "mps2-an500           ARM MPS2 with AN500\nvirt                 virt\n")


def result(argv, output="", code=0, outcome=None, error=""):
    outcome = outcome or (ProbeOutcome.OK if code == 0 else ProbeOutcome.EXIT_ERROR)
    return ProbeResult(tuple(argv), outcome, code, output, 0.0, error=error)


def scripted(answers, calls=None):
    """A runner answering by the first matching argument; version queries use key '--version'."""
    def run(argv, timeout=8, cancel=None):
        if calls is not None:
            calls.append(list(argv))
        for key, answer in answers.items():
            if key in argv:
                return dataclasses.replace(answer, argv=tuple(argv))
        return result(argv, "", 1, error="unexpected")
    return run


def tool(tmp_path, name="tool", text="x"):
    path = tmp_path / name
    path.write_text(text)
    path.chmod(0o755)
    return str(path)


# ------------------------------------------------------------------ policy
def test_a_tested_release_is_tested_and_an_unlisted_one_is_unknown_not_blocked():
    policy = hs.DEFAULT_POLICY
    assert policy.evaluate("gdb", parse_version("16.3"), "linux")[0] is Compat.TESTED
    assert policy.evaluate("gdb", parse_version("15.2"), "linux")[0] is Compat.UNKNOWN
    assert policy.evaluate("openocd", parse_version("0.12.0"), "linux")[0] is Compat.UNKNOWN
    assert policy.evaluate("gdb", None)[0] is Compat.UNRECOGNIZED


def test_tested_versions_are_only_claimed_on_the_platform_they_were_tested_on():
    compat, reason, _ = hs.DEFAULT_POLICY.evaluate("renode", parse_version("1.17.1"), "win32")
    assert compat is Compat.UNKNOWN and "linux" in reason
    assert hs.DEFAULT_POLICY.evaluate("renode", parse_version("1.17.1"), "linux")[0] is Compat.TESTED


def test_the_production_policy_invents_no_version_boundaries():
    assert hs.DEFAULT_POLICY.rules == ()
    for release in ("0.0.1", "1.0", "999.0"):
        assert hs.DEFAULT_POLICY.evaluate("qemu", parse_version(release), "linux")[0] is Compat.UNKNOWN


def test_prereleases_of_a_tested_release_are_not_tested():
    assert hs.DEFAULT_POLICY.evaluate("qemu", parse_version("9.2.4-rc1"), "linux")[0] is Compat.UNKNOWN
    assert hs.DEFAULT_POLICY.evaluate("qemu", parse_version("9.2.4-rc1"), "linux")[1].startswith("9.2.4-rc1 is a pre-release")


def test_explicit_rules_win_and_cover_inclusive_ranges():
    policy = CompatPolicy(rules=(
        VersionRule("gdb", Compat.INCOMPATIBLE, "Test rule: too old.", maximum="9.9"),
        VersionRule("gdb", Compat.LIMITED, "Test rule: no memory.", minimum="10.0", maximum="11.2",
                    restricts=(("memory", "no memory"),)),
    ))
    assert policy.evaluate("gdb", parse_version("9.9"))[0] is Compat.INCOMPATIBLE
    assert policy.evaluate("gdb", parse_version("10.0"))[0] is Compat.LIMITED
    assert policy.evaluate("gdb", parse_version("11.2"))[2] == (("memory", "no memory"),)
    assert policy.evaluate("gdb", parse_version("11.3"))[0] is Compat.UNKNOWN
    assert policy.evaluate("qemu", parse_version("1.0"))[0] is Compat.UNKNOWN


# ------------------------------------------------------------------ inspection
def test_no_path_is_missing_with_the_resolution_problem():
    found = inspect_tool(ToolRequest("gdb", "", problem="The configured path '/x' does not exist."))
    assert found.state is HealthState.MISSING and "does not exist" in found.reason and not found.usable
    assert inspect_tool(ToolRequest("gdb", "")).reason.startswith("Not found")


@pytest.mark.parametrize("tested_platforms,expected", [
    ((sys.platform,), Compat.TESTED),
    ((), Compat.UNKNOWN),
])
def test_a_healthy_tool_reports_version_vendor_probe_and_timing(tmp_path, tested_platforms, expected):
    path = tool(tmp_path)
    run = scripted({"--version": result(["x"], GDB_VERSION), "-nx": result(["x"], GDB_OK)})
    policy = dataclasses.replace(hs.DEFAULT_POLICY, tested_platforms=tested_platforms)
    found = inspect_tool(ToolRequest("gdb", path), run, policy=policy)
    assert found.state is HealthState.AVAILABLE and found.compat is expected and found.usable
    assert found.version_text == "16.3" and found.vendor == "Debian 16.3-1" and found.raw_version.startswith("GNU gdb")
    assert found.probe[-1] == "--version" and found.negotiated and "pending-breakpoints" in found.features
    assert found.identity.size > 0 and found.checked_at > 0


def test_a_hanging_tool_is_unresponsive_and_not_usable(tmp_path):
    run = scripted({"--version": result(["x"], "", None, ProbeOutcome.TIMEOUT)})
    found = inspect_tool(ToolRequest("openocd", tool(tmp_path)), run)
    assert found.state is HealthState.UNRESPONSIVE and not found.usable and "did not answer" in found.reason


def test_a_tool_that_cannot_start_or_fails_without_a_version_is_probe_failed(tmp_path):
    path = tool(tmp_path)
    missing = inspect_tool(ToolRequest("openocd", path), scripted({"--version": result(["x"], "", None, ProbeOutcome.NOT_STARTED, "Exec format error")}))
    assert missing.state is HealthState.PROBE_FAILED and "does not start" in missing.reason
    broken = inspect_tool(ToolRequest("openocd", path), scripted({"--version": result(["x"], "error while loading shared libraries", 127)}))
    assert broken.state is HealthState.PROBE_FAILED and "shared libraries" in broken.reason


def test_a_version_with_a_nonzero_exit_still_counts_as_a_version(tmp_path):
    run = scripted({"--version": result(["x"], "Open On-Chip Debugger 0.12.0\n", 1)})
    found = inspect_tool(ToolRequest("openocd", tool(tmp_path)), run)
    assert found.version_text == "0.12.0" and found.usable and found.exit_code == 1


def test_unrecognised_output_fails_closed_to_unknown(tmp_path):
    run = scripted({"--version": result(["x"], "usage: tool [options]\n")})
    found = inspect_tool(ToolRequest("openocd", tool(tmp_path)), run)
    assert found.state is HealthState.UNKNOWN and found.compat is Compat.UNRECOGNIZED and found.version is None
    assert not found.usable and any("not recognised" in text for text in found.diagnostics)


def test_a_missing_companion_limits_the_tool(tmp_path):
    run = scripted({"--version": result(["x"], "GNU objcopy (2.44-3) 2.44")})
    found = inspect_tool(ToolRequest("arm-binutils", tool(tmp_path), missing_companions=("arm-none-eabi-size",)), run)
    assert found.state is HealthState.LIMITED and found.compat is Compat.MISSING_DEPENDENCY
    assert found.reason == "Missing: arm-none-eabi-size" and found.usable


def test_a_cancelled_probe_is_not_a_verdict(tmp_path):
    run = scripted({"--version": result(["x"], "", None, ProbeOutcome.CANCELLED)})
    found = inspect_tool(ToolRequest("gdb", tool(tmp_path)), run)
    assert found.state is HealthState.UNKNOWN and found.outcome == "cancelled"


def test_an_injected_incompatible_rule_marks_the_tool_incompatible(tmp_path):
    policy = CompatPolicy(rules=(VersionRule("openocd", Compat.INCOMPATIBLE, "Test rule: 0.12 is rejected.", minimum="0.12", maximum="0.12.99"),))
    run = scripted({"--version": result(["x"], "Open On-Chip Debugger 0.12.0")})
    found = inspect_tool(ToolRequest("openocd", tool(tmp_path)), run, policy=policy)
    assert found.state is HealthState.INCOMPATIBLE and found.reason == "Test rule: 0.12 is rejected." and not found.usable


def test_output_beyond_the_cap_is_reported(tmp_path):
    big = ProbeResult(("x",), ProbeOutcome.OK, 0, "Open On-Chip Debugger 0.12.0", 0.0, truncated=True)
    found = inspect_tool(ToolRequest("openocd", tool(tmp_path)), scripted({"--version": big}))
    assert any("more output" in text for text in found.diagnostics)


# ------------------------------------------------------------------ negotiation
def gdb_runner(features_answer):
    return scripted({"--version": result(["x"], GDB_VERSION), "-nx": features_answer})


def test_a_gdb_that_cannot_target_arm_is_incompatible(tmp_path):
    native = '^done,features=["frozen-varobjs","pending-breakpoints","data-read-memory-bytes"]\nThe target architecture is set to "auto" (currently "i386:x86-64").\n'
    found = inspect_tool(ToolRequest("gdb", tool(tmp_path)), gdb_runner(result(["x"], native)))
    assert found.state is HealthState.INCOMPATIBLE and "Arm" in found.reason and not found.usable


def test_missing_mi_features_restrict_only_the_capabilities_that_need_them(tmp_path):
    answer = '^done,features=["frozen-varobjs","thread-info"]\nThe target architecture is set to "armv7".\n'
    found = inspect_tool(ToolRequest("gdb", tool(tmp_path)), gdb_runner(result(["x"], answer)))
    assert found.state is HealthState.LIMITED and found.usable
    assert set(dict(found.restrictions)) == {"memory", "breakpoints"}
    assert "data-read-memory-bytes" in found.restriction("memory")
    assert found.restriction("registers") == ""


def test_a_failed_feature_probe_is_a_diagnostic_not_a_verdict(tmp_path):
    for answer in (result(["x"], "", None, ProbeOutcome.TIMEOUT), result(["x"], "no mi here\n")):
        found = inspect_tool(ToolRequest("gdb", tool(tmp_path)), gdb_runner(answer))
        assert found.state is HealthState.AVAILABLE and not found.negotiated and not found.restrictions
        assert any("GDB feature probe" in text for text in found.diagnostics)


def test_negotiation_can_be_turned_off(tmp_path):
    calls = []
    run = scripted({"--version": result(["x"], GDB_VERSION)}, calls)
    found = inspect_tool(ToolRequest("gdb", tool(tmp_path), negotiate=False), run)
    assert len(calls) == 1 and not found.negotiated and found.state is HealthState.AVAILABLE


def qemu_runner(boards):
    return scripted({"--version": result(["x"], QEMU_VERSION), "-machine": result(["x"], boards)})


def test_qemu_with_every_mapped_board_is_available_and_lists_them(tmp_path):
    found = inspect_tool(ToolRequest("qemu", tool(tmp_path)), qemu_runner(BOARDS))
    assert found.state is HealthState.AVAILABLE and found.negotiated
    assert {"board:netduino2", "board:mps2-an500"} <= set(found.features) and "board:virt" not in found.features


def test_qemu_missing_some_boards_is_limited_per_board(tmp_path):
    subset = "Supported machines are:\nnetduino2 x\nmps2-an385 y\nvirt z\n"
    found = inspect_tool(ToolRequest("qemu", tool(tmp_path)), qemu_runner(subset))
    assert found.state is HealthState.LIMITED and found.usable
    assert set(dict(found.restrictions)) == {"board:netduinoplus2", "board:mps2-an386", "board:mps2-an500"}


def test_qemu_with_none_of_the_mapped_boards_is_incompatible(tmp_path):
    found = inspect_tool(ToolRequest("qemu", tool(tmp_path)), qemu_runner("Supported machines are:\nvirt x\n"))
    assert found.state is HealthState.INCOMPATIBLE and not found.usable


def test_an_unreadable_qemu_board_list_is_only_a_diagnostic(tmp_path):
    found = inspect_tool(ToolRequest("qemu", tool(tmp_path)), qemu_runner("something else\n"))
    assert found.state is HealthState.AVAILABLE and any("no boards" in text for text in found.diagnostics)


def test_to_dict_redacts_paths_and_serialises(tmp_path):
    import json
    run = scripted({"--version": result(["x"], "Open On-Chip Debugger 0.12.0")})
    found = inspect_tool(ToolRequest("openocd", tool(tmp_path)), run)
    text = json.dumps(found.to_dict(lambda value: value.replace(str(tmp_path), "<scratch>")))
    assert str(tmp_path) not in text and "<scratch>" in text


# ------------------------------------------------------------------ service
class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def service(runner, **kwargs):
    kwargs.setdefault("monotonic", Clock())
    return HealthService(runner=runner, **kwargs)


def version_runner(output="Open On-Chip Debugger 0.12.0", calls=None, delay=0.0, gate=None):
    def run(argv, timeout=8, cancel=None):
        if calls is not None:
            calls.append(list(argv))
        if gate is not None:
            gate.wait(10)
        if delay and cancel is not None and cancel.wait(delay):
            return result(argv, "", None, ProbeOutcome.CANCELLED)
        return result(argv, output)
    return run


def test_equal_concurrent_requests_share_one_probe(tmp_path):
    calls, gate = [], threading.Event()
    svc = service(version_runner(calls=calls, gate=gate))
    path = tool(tmp_path)
    first = svc.request(ToolRequest("openocd", path))
    second = svc.request(ToolRequest("openocd", path))
    assert first is second
    gate.set()
    assert first.wait(5).state is HealthState.AVAILABLE
    assert len(calls) == 1 and svc.probe_count == 1
    svc.shutdown(wait=True)


def test_a_fresh_answer_is_cached_and_a_forced_refresh_probes_again(tmp_path):
    calls = []
    svc = service(version_runner(calls=calls))
    path = tool(tmp_path)
    svc.request(ToolRequest("openocd", path)).wait(5)
    cached = svc.request(ToolRequest("openocd", path))
    assert cached.done.is_set() and cached.result.usable and len(calls) == 1
    svc.request(ToolRequest("openocd", path), force=True).wait(5)
    assert len(calls) == 2
    svc.shutdown(wait=True)


def test_answers_expire_and_failures_expire_sooner(tmp_path):
    calls, clock = [], Clock()
    svc = HealthService(runner=version_runner(calls=calls), monotonic=clock, soft_ttl=300, failure_ttl=15)
    path = tool(tmp_path)
    svc.request(ToolRequest("openocd", path)).wait(5)
    clock.now += 299
    assert svc.request(ToolRequest("openocd", path)).done.is_set() and len(calls) == 1
    clock.now += 2
    svc.request(ToolRequest("openocd", path)).wait(5)
    assert len(calls) == 2
    failing = HealthService(runner=version_runner("nonsense\n", calls=calls), monotonic=clock, soft_ttl=300, failure_ttl=15)
    failing.request(ToolRequest("openocd", path)).wait(5)
    before = len(calls)
    clock.now += 16
    failing.request(ToolRequest("openocd", path)).wait(5)
    assert len(calls) == before + 1, "a failed or unknown result must not be cached for the full lifetime"
    svc.shutdown(wait=True)
    failing.shutdown(wait=True)


def test_lookup_never_runs_anything_and_returns_stale_past_max_age(tmp_path):
    calls, clock = [], Clock()
    svc = HealthService(runner=version_runner(calls=calls), monotonic=clock, max_age=3600)
    path = tool(tmp_path)
    assert svc.lookup("openocd", path) is None and not calls
    svc.request(ToolRequest("openocd", path)).wait(5)
    assert svc.lookup("openocd", path).state is HealthState.AVAILABLE
    clock.now += 3601
    stale = svc.lookup("openocd", path)
    assert stale.state is HealthState.STALE and not stale.usable and "refresh" in stale.reason
    assert len(calls) == 1
    svc.shutdown(wait=True)


def test_replacing_the_executable_invalidates_the_cached_answer(tmp_path):
    calls = []
    svc = service(version_runner(calls=calls))
    path = tool(tmp_path, text="one")
    svc.request(ToolRequest("openocd", path)).wait(5)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("a different, longer program")
    assert svc.lookup("openocd", path) is None
    svc.request(ToolRequest("openocd", path)).wait(5)
    assert len(calls) == 2
    svc.shutdown(wait=True)


def test_a_changed_library_or_path_environment_is_a_different_answer(tmp_path, monkeypatch):
    calls = []
    svc = service(version_runner(calls=calls))
    path = tool(tmp_path)
    monkeypatch.setenv("LD_LIBRARY_PATH", "/one")
    svc.request(ToolRequest("openocd", path)).wait(5)
    monkeypatch.setenv("LD_LIBRARY_PATH", "/two")
    assert svc.lookup("openocd", path) is None
    svc.request(ToolRequest("openocd", path)).wait(5)
    assert len(calls) == 2
    svc.shutdown(wait=True)


def test_a_result_for_a_superseded_configuration_is_discarded(tmp_path):
    gate, delivered = threading.Event(), []
    calls = []
    svc = service(version_runner(calls=calls, gate=gate))
    old, new = tool(tmp_path, "old"), tool(tmp_path, "new")
    first = svc.request(ToolRequest("openocd", old), on_done=delivered.append)
    second = svc.request(ToolRequest("openocd", new), on_done=delivered.append)
    gate.set()
    assert second.wait(5).path == new
    assert first.wait(5) is None and first.obsolete
    assert [item.path for item in delivered] == [new]
    assert svc.lookup("openocd", old) is None
    svc.shutdown(wait=True)


def test_invalidate_cancels_a_running_check_and_drops_its_result(tmp_path):
    svc = service(version_runner(delay=10))
    ticket = svc.request(ToolRequest("openocd", tool(tmp_path)))
    time.sleep(0.1)
    svc.invalidate("openocd")
    assert ticket.cancel.is_set() and ticket.wait(5) is None
    assert svc.lookup("openocd", tool(tmp_path, "other")) is None
    svc.shutdown(wait=True)


def test_the_last_subscriber_cancels_a_probe_but_a_shared_one_survives(tmp_path):
    svc = service(version_runner(delay=10))
    path = tool(tmp_path)
    first = svc.request(ToolRequest("openocd", path))
    second = svc.request(ToolRequest("openocd", path))
    assert first is second and first.subscribers == 2
    svc.release(first)
    time.sleep(0.1)
    assert not first.cancel.is_set()
    svc.release(first)
    assert first.wait(5) is None and first.cancel.is_set()
    svc.shutdown(wait=True)


def test_shutdown_during_a_probe_cancels_it_and_returns_quickly(tmp_path):
    started = threading.Event()

    def slow(argv, timeout=8, cancel=None):
        started.set()
        cancel.wait(30)
        return result(argv, "", None, ProbeOutcome.CANCELLED)
    svc = service(slow)
    ticket = svc.request(ToolRequest("openocd", tool(tmp_path)))
    assert started.wait(5)
    begin = time.monotonic()
    svc.shutdown(wait=True)
    assert time.monotonic() - begin < 3 and ticket.wait(1) is None
    late = svc.request(ToolRequest("openocd", tool(tmp_path)))
    assert late.done.is_set() and late.result is None, "a stopped service accepts no work"


def test_an_internal_error_becomes_probe_failed_and_the_pool_survives(tmp_path):
    state = {"first": True}

    def flaky(argv, timeout=8, cancel=None):
        if state["first"]:
            state["first"] = False
            raise RuntimeError("boom")
        return result(argv, "Open On-Chip Debugger 0.12.0")
    svc = service(flaky)
    first = svc.request(ToolRequest("openocd", tool(tmp_path))).wait(5)
    assert first.state is HealthState.PROBE_FAILED and "boom" in first.reason
    second = svc.request(ToolRequest("openocd", tool(tmp_path, "again"))).wait(5)
    assert second.state is HealthState.AVAILABLE
    svc.shutdown(wait=True)


def test_a_failing_callback_does_not_break_the_service(tmp_path):
    svc = service(version_runner())

    def bad(_health):
        raise ValueError("callback bug")
    ticket = svc.request(ToolRequest("openocd", tool(tmp_path)), on_done=bad)
    assert ticket.wait(5).usable
    assert svc.request(ToolRequest("openocd", tool(tmp_path)), force=True).wait(5).usable
    svc.shutdown(wait=True)


def test_parallelism_is_bounded(tmp_path):
    active, peak, lock = [0], [0], threading.Lock()

    def counting(argv, timeout=8, cancel=None):
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        time.sleep(0.15)
        with lock:
            active[0] -= 1
        return result(argv, "Open On-Chip Debugger 0.12.0")
    svc = HealthService(workers=2, runner=counting)
    tickets = [svc.request(ToolRequest(f"tool{n}", tool(tmp_path, f"t{n}"))) for n in range(6)]
    assert all(ticket.wait(10) is not None for ticket in tickets)
    assert peak[0] <= 2
    svc.shutdown(wait=True)


def test_process_and_probe_counts_are_reported(tmp_path):
    svc = service(scripted({"--version": result(["x"], GDB_VERSION), "-nx": result(["x"], GDB_OK)}))
    svc.request(ToolRequest("gdb", tool(tmp_path))).wait(5)
    assert svc.probe_count == 1 and svc.process_count == 2
    svc.shutdown(wait=True)


def test_the_default_service_is_shared_and_resettable():
    hs.reset_default_service()
    first = hs.default_service()
    assert hs.default_service() is first
    hs.reset_default_service()
    assert hs.default_service() is not first
    hs.reset_default_service()
