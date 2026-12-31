"""Paired sampler timings on owned, pinned simulator processes (not hardware)."""

import importlib.util
import json
import os
import platform
import re
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from forgem.core import builder
from forgem.core.checker import _free_port
from forgem.core.elfinfo import read_elf
from forgem.core.simulator import discard_workdir, plan_simulation
from forgem.core.templates import create_project
from forgem.debug import live
from forgem.debug.gdb_controller import GdbProcess
from test_real_simulation import COUNTER, toolchain, write_main


def load_baseline(path):
    spec = importlib.util.spec_from_file_location("accepted_live_snapshot", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def measure(module, channel, address, channels, rate):
    read_durations = []

    class TimedMemory:
        def __init__(self):
            self.memory = module.connect(*channel)
            self.name = self.memory.name

        def read(self, address, size):
            began = time.perf_counter_ns()
            try:
                return self.memory.read(address, size)
            finally:
                read_durations.append(time.perf_counter_ns() - began)

        def close(self):
            self.memory.close()

    sampler = module.Sampler(TimedMemory, rate_hz=rate)
    for index in range(channels):
        sampler.add(module.Signal(f"counter-{index}", address))
    first = threading.Event()
    sampler.extra_reads.append(lambda *_: first.set())
    sampler.start()
    assert first.wait(20), sampler.error
    began = time.monotonic()
    time.sleep(3.0 if channel[0] == "renode" and channels == 16 else 1.0)
    stop = time.monotonic()
    sampler.stop()
    ended = time.monotonic()
    assert not sampler.error and not sampler.closing
    times, values = sampler.snapshot("counter-0")
    assert len(times) >= 2 and values[-1] != values[0]
    intervals = [later - earlier for earlier, later in zip(times, times[1:])]
    windows = getattr(sampler.traces[0], "windows", ())
    durations = [window.end_ns - window.begin_ns for window in windows]
    result = {"channels": channels, "requested_hz": rate,
              "actual_hz": (len(times) - 1) / (times[-1] - times[0]),
              "wall_s": stop - began, "rounds": len(times),
              "median_interval_s": statistics.median(intervals),
              "max_interval_s": max(intervals),
              "intervals_over_110_percent_period": sum(gap > 1.1 / rate for gap in intervals),
              "median_read_window_ns": statistics.median(durations) if durations else None,
              "max_read_window_ns": max(durations) if durations else None,
              "transport_reads": len(read_durations),
              "median_transport_read_ns": statistics.median(read_durations),
              "sum_transport_read_ns": sum(read_durations),
              "stop_ms": (ended - stop) * 1000,
              "accounting": sampler.accounting() if hasattr(sampler, "accounting") else None}
    if hasattr(sampler, "dispose"):
        sampler.dispose()
    return result


def engine_trials(engine, base, folder, cases):
    project = create_project(str(folder), "counter", "STM32F103C8T6", with_release=False)
    write_main(project, COUNTER)
    tools = toolchain(renode=engine == "renode", qemu=engine == "qemu")
    assert builder.build(project, tools, lambda *_: None).success
    elf = read_elf(project.elf_path())
    address = elf.symbols["g_count"].value
    port = _free_port()
    plan = plan_simulation(project, project.target(), tools, port)
    assert plan.backend == engine and plan.live
    process = subprocess.Popen(plan.argv, cwd=plan.workdir or None,
                               stdout=subprocess.PIPE if engine == "renode" else subprocess.DEVNULL,
                               stderr=subprocess.STDOUT, text=True)
    results = []
    try:
        if process.stdout:
            ready = threading.Event()

            def drain():
                for line in process.stdout:
                    if re.search(plan.ready_pattern, line):
                        ready.set()

            reader = threading.Thread(target=drain)
            reader.start()
            assert ready.wait(60), "Renode did not announce readiness"
        else:
            reader = None
            time.sleep(.6)
        with GdbProcess([tools.gdb, "--interpreter=mi2", "-nx", "-q", project.elf_path()]) as gdb:
            gdb.ctl.setup()
            assert not gdb.call(f"-target-select remote 127.0.0.1:{port}", 30).is_error
            gdb.ctl.exec_continue()
            for channels, rate, repeat, label in cases:
                module = base if label == "baseline" else live
                print(engine, channels, rate, repeat, label, file=sys.stderr, flush=True)
                facts = measure(module, plan.live, address, channels, rate)
                results.append({"engine": engine, "implementation": label,
                                "repeat": repeat, **facts})
                print(json.dumps(results[-1]), file=sys.stderr, flush=True)
    finally:
        process.terminate()
        process.wait(15)
        if process.stdout:
            reader.join(5)
            process.stdout.close()
            assert not reader.is_alive()
        if plan.owns_workdir:
            assert discard_workdir(plan), "owned simulator work directory was not released"
    return results


def main():
    baseline = load_baseline(sys.argv[1])
    with tempfile.TemporaryDirectory(prefix="forgem-m42-real-bench-") as tmp:
        folder = Path(tmp)
        config = folder / "config"
        config.mkdir()
        os.environ["FORGEM_CONFIG_DIR"] = str(config)
        cases = [(channels, rate, repeat, label)
                 for channels in (1, 16) for rate in (200, 2000) for repeat in range(2)
                 for label in (("baseline", "hardened") if repeat == 0 else ("hardened", "baseline"))]
        engine = sys.argv[2]
        trials = []
        if engine in ("qemu", "renode-paired"):
            actual_engine = "renode" if engine == "renode-paired" else engine
            trials.extend(engine_trials(actual_engine, baseline, folder / engine, cases))
        elif engine == "renode":
            for index, case in enumerate(cases):
                trials.extend(engine_trials(engine, baseline, folder / f"{engine}-{index}", [case]))
        elif engine == "renode-reconnect":
            failures = []
            for label in ("baseline", "hardened"):
                try:
                    trials.extend(engine_trials("renode", baseline, folder / label,
                                                [(1, 200, index, label) for index in range(4)]))
                except AssertionError as error:
                    failures.append({"implementation": label, "failure": str(error)})
            print(json.dumps({"reconnect_failures": failures, "completed_groups": trials}, indent=2))
            if failures:
                sys.exit(1)
            return
        else:
            raise ValueError("expected qemu, renode, renode-paired or renode-reconnect")
        print(json.dumps({"python": sys.version, "platform": platform.platform(),
                          "workload": "counter firmware; sequential reads of one address; "
                                      + ("fresh process per trial" if engine == "renode"
                                         else "paired trials on one simulator process"),
                          "trials": trials}, indent=2))


if __name__ == "__main__":
    main()
