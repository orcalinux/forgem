"""Pure sampled RTOS graph state; target execution and acquisition are independent."""

from dataclasses import dataclass


@dataclass(frozen=True)
class GraphState:
    connected: bool = False
    available: bool = False
    kernel: bool = False
    target: str = ""
    requested: bool = False
    running: bool = False
    recorded: bool = False
    error: str = ""
    closing: bool = False


@dataclass(frozen=True)
class GraphControls:
    start_enabled: bool
    active: bool
    clear_enabled: bool
    label: str
    glyph: str
    status: str
    explanation: str


def derive(state: GraphState, unavailable: str = "") -> GraphControls:
    active = state.requested and state.running and state.connected
    ready = state.available and state.kernel and state.target in ("running", "stopped")
    if active:
        status = "Sampling · target halted" if state.target == "stopped" else "Sampling · target running"
        text = ("Periodic observations of the running-task pointer; short executions may be missed. "
                "Observed shares are sample proportions, not measured CPU utilization or an event trace.")
    elif state.error and state.requested:
        status = "Acquisition failed"
        text = state.error + " · Recorded observations remain available. Start retries the connection."
    elif state.closing and state.connected and state.available:
        status = "Stopped · closing the side channel"
        text = ("Acquisition has stopped; the live-memory connection is closing in the background. "
                "Recorded observations are kept, and Start reconnects once it has closed.")
    elif not state.connected:
        status = "Recorded observations" if state.recorded else "Not connected"
        text = unavailable or "Start a debug session with a live-memory channel to sample FreeRTOS."
    elif not state.available:
        status = "Live sampling unavailable"
        text = unavailable
    elif not state.kernel:
        status = "FreeRTOS not detected"
        text = "The loaded image has no running-task symbol. Bare-metal projects do not provide RTOS graphs."
    elif state.target not in ("running", "stopped"):
        status = "Connecting"
        text = "Waiting for the debugger and loaded firmware."
    else:
        status = "Ready · target halted" if state.target == "stopped" else "Ready"
        text = ("Start records sampled task observations. Halting the target does not stop the sampler; "
                "repeated halted-task observations do not represent scheduling activity.")
    return GraphControls(ready or active, active, state.recorded,
                         "Stop Live Graphs" if active else "Start Live Graphs",
                         "square" if active else "play", status, text)
