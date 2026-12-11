"""The Logic Analyzer's state model: one source of truth for its controls.

The analyzer has four independent dimensions that earlier code folded into
two booleans, which let *Pause* look active while nothing was connected:

* **link** - is there a debug session, and does it have a live-memory side
  channel (OpenOCD or a simulator; pyOCD has none)?
* **target** - is the CPU running or halted?  Sampling keeps reading memory
  in both cases; halted values simply do not change.
* **acquisition** - is the sampler thread reading memory, idle, or did it
  fail?
* **view** - is the waveform following the newest samples, or frozen
  (*Pause View*)?  Freezing the view never stops acquisition.

``closing`` is a transitional fact, not an acquisition state: a stopped run
may still be closing its side-channel connection in the background.  Stop
never waits for it and Start stays available (the new run connects once the
old connection has closed); only the status line says so.

``derive()`` turns one ``AnalyzerState`` into the complete set of control
properties, so every button, label and empty state is computed from the same
facts and no impossible combination can be shown.  It has no Qt dependency
and is unit-tested directly.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Link(Enum):
    DISCONNECTED = "disconnected"   # no debug session
    NO_CHANNEL = "no-channel"       # a session without a live-memory side channel (pyOCD)
    CONNECTED = "connected"         # sampling is possible


class Target(Enum):
    UNKNOWN = "unknown"
    STARTING = "starting"
    RUNNING = "running"
    HALTED = "halted"


class Acquisition(Enum):
    IDLE = "idle"
    ACTIVE = "active"
    FAILED = "failed"


@dataclass(frozen=True)
class AnalyzerState:
    link: Link = Link.DISCONNECTED
    target: Target = Target.UNKNOWN
    acquisition: Acquisition = Acquisition.IDLE
    view_paused: bool = False
    enabled_signals: int = 0
    signals: int = 0
    recorded: bool = False
    channel: str = ""
    error: str = ""
    closing: bool = False


@dataclass(frozen=True)
class AnalyzerControls:
    start_enabled: bool
    start_text: str
    start_icon: str
    start_tooltip: str
    pause_enabled: bool
    pause_checked: bool
    pause_text: str
    pause_icon: str
    pause_tooltip: str
    clear_enabled: bool
    export_enabled: bool
    empty_title: str
    empty_text: str
    status: str


START_TIP = "Start acquisition: read the signals while the program runs (the CPU is not stopped)"
STOP_TIP = "Stop acquisition. Recorded samples stay available to inspect and export"
PAUSE_TIP = "Pause View: freeze the waveform to inspect it. Acquisition continues in the background"
RESUME_TIP = "Resume View: follow the newest samples again"
PAUSE_IDLE_TIP = "Pause View is available while acquisition is running"
CLOSING_STATUS = "Acquisition stopped · closing the side channel"


def from_session_state(state: str | None) -> Target:
    return {"starting": Target.STARTING, "running": Target.RUNNING,
            "stopped": Target.HALTED}.get(state or "", Target.UNKNOWN)


def derive(state: AnalyzerState, why_unavailable: str = "") -> AnalyzerControls:
    connected = state.link is Link.CONNECTED
    active = connected and state.acquisition is Acquisition.ACTIVE
    start_enabled = connected and state.target is not Target.STARTING and (active or state.enabled_signals > 0)
    if active:
        start_tip = STOP_TIP
    elif not connected:
        start_tip = "Start acquisition: " + (why_unavailable or "needs a debug session with live sampling")
    elif state.target is Target.STARTING:
        start_tip = "Waiting for the debug session to finish connecting"
    elif state.enabled_signals == 0:
        start_tip = "Add or enable at least one signal to start acquisition"
    else:
        start_tip = START_TIP
    paused = active and state.view_paused

    if state.link is Link.DISCONNECTED:
        title = "Recorded samples" if state.recorded else "Not connected"
    elif state.link is Link.NO_CHANNEL:
        title = "Live sampling unavailable"
    elif state.signals == 0:
        title = "No signals"
    else:
        title = "Ready"
    if state.link is not Link.CONNECTED:
        text = ("Debugging has ended. The last recording stays here to inspect or export as CSV."
                if state.recorded and state.link is Link.DISCONNECTED else why_unavailable)
    elif state.signals == 0:
        text = "Type a variable, bit or register above, or right-click a variable in the editor or Watch."
    else:
        text = "Press Start to begin acquisition."

    if state.acquisition is Acquisition.FAILED:
        status = f"Acquisition stopped: {state.error or 'the side channel closed'}"
    elif active:
        status = ""      # the analyzer writes the live sampling line every frame
    elif state.closing and connected:
        status = CLOSING_STATUS
    elif connected:
        halted = " · target halted: values will not change until it runs" if state.target is Target.HALTED else ""
        status = f"Ready · sampled memory via {state.channel} · host timing, not hardware trace{halted}"
    elif state.recorded:
        status = "Debug session ended · showing the last recording"
    else:
        status = ""
    return AnalyzerControls(
        start_enabled=start_enabled,
        start_text="Stop" if active else "Start",
        start_icon="square" if active else "play",
        start_tooltip=start_tip,
        pause_enabled=active,
        pause_checked=paused,
        pause_text="Resume View" if paused else "Pause View",
        pause_icon="play" if paused else "halt",
        pause_tooltip=RESUME_TIP if paused else (PAUSE_TIP if active else PAUSE_IDLE_TIP),
        clear_enabled=state.recorded,
        export_enabled=state.recorded,
        empty_title=title,
        empty_text=text,
        status=status,
    )
