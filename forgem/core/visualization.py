"""Portable visualization configuration. Measurement buffers are deliberately separate."""

from __future__ import annotations

import json
import math
import re

from forgem.debug.live import LiveError, Signal, resolve_signal


PROFILE_VERSION = 1


def make_profile(signals: list[Signal], window_s: float, rate_hz: int) -> dict:
    return {
        "forgem_visualization": PROFILE_VERSION,
        "window_s": window_s,
        "rate_hz": rate_hz,
        "signals": [{"expression": signal.expression or signal.label, "label": signal.display_label,
                     "color": signal.color, "enabled": signal.enabled, "format": signal.display_format,
                     "kind": signal.kind, "bit": signal.bit, "bit_width": signal.bit_width} for signal in signals],
    }


def resolve_profile(data: dict, elf=None, svd=None, declarations=None) -> tuple[list[Signal], float, int]:
    if not isinstance(data, dict) or data.get("forgem_visualization") != PROFILE_VERSION:
        raise ValueError("Unsupported visualization profile version.")
    window, rate = data.get("window_s", 5), data.get("rate_hz", 200)
    if (type(window) not in (int, float) or not math.isfinite(window) or not 0.05 <= window <= 600
            or type(rate) is not int or not 5 <= rate <= 2000):
        raise ValueError("Time window must be 0.05–600 seconds; sample request must be 5–2000 Hz.")
    entries = data.get("signals")
    if not isinstance(entries, list) or len(entries) > 256:
        raise ValueError("A profile must contain at most 256 signals.")
    signals, expressions, errors = [], set(), []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Every signal must be an object.")
        expression = entry.get("expression", "")
        if not isinstance(expression, str) or not expression.strip() or len(expression) > 512:
            raise ValueError("Each signal needs an expression of 1–512 characters.")
        if expression in expressions:
            raise ValueError(f"Duplicate signal expression: {expression}")
        expressions.add(expression)
        try:
            signal = resolve_signal(expression, elf, svd, declarations)
        except LiveError as exc:
            errors.append(str(exc))
            continue
        label, color = entry.get("label", ""), entry.get("color", "")
        if not isinstance(label, str) or len(label) > 256 or not isinstance(color, str):
            raise ValueError("Invalid signal label or color.")
        if color and not re.fullmatch(r"#[0-9a-fA-F]{6}|@\d{1,3}", color):
            raise ValueError("Signal colors must be #RRGGBB or a theme series such as @0.")
        kind, bit = entry.get("kind", signal.kind), entry.get("bit", signal.bit)
        width = entry.get("bit_width", signal.bit_width)
        display_format = entry.get("format", "decimal")
        if (kind not in ("unsigned", "signed", "float") or (kind == "float" and signal.size not in (4, 8))
                or type(bit) is not int or not -1 <= bit < 8 * signal.size
                or type(width) is not int or not 1 <= width <= 64
                or (bit >= 0 and bit + width > signal.size * 8)
                or display_format not in ("decimal", "hex", "binary")
                or (kind == "float" and bit < 0 and display_format != "decimal")
                or type(entry.get("enabled", True)) is not bool):
            raise ValueError(f"Invalid interpretation for {expression}.")
        signal.expression, signal.display_label, signal.color = expression, label, color
        signal.enabled = entry.get("enabled", True)
        signal.display_format, signal.kind, signal.bit, signal.bit_width = display_format, kind, bit, width
        signals.append(signal)
    if errors:
        raise ValueError("No configuration was changed. Resolve these expressions first:\n" + "\n".join(errors[:12]))
    return signals, float(window), rate


def read_profile(path: str) -> dict:
    with open(path, encoding="utf-8") as stream:
        text = stream.read(1024 * 1024 + 1)
    if len(text) > 1024 * 1024:
        raise ValueError("The profile exceeds 1 MiB.")
    return json.loads(text)
