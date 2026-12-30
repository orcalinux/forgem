"""EVT-01 M4.1: clock domains, epochs, wraparound, explicit mappings and ordered merge
(EVT-AC4, AC5, AC6, AC7).  All data is test-authored and deterministic."""

from __future__ import annotations

import sys
from fractions import Fraction

import pytest

sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from event_fixtures import clock, descriptor, event  # noqa: E402

from forgem.core.events import (
    Anchor, Clock, ClockError, ClockMapping, ClockMismatch, Domain, OrderingRefused,
    OutsideValidity, Segment, Span, Unwrapper, check_timestamp, comparable, compare, merge)
from forgem.core.events.clocks import UNITS


def test_domain_vocabulary_and_units():
    assert len(Domain) == 12 and set(UNITS) == set(Domain)
    assert Clock("renode-virtual", "machine-0", "ps").unit == "ps"
    assert Clock("device-local", "probe-1", "ticks-32k").unit == "ticks-32k"
    for domain, unit in (("host-monotonic", "us"), ("instruction-order", "ns"),
                         ("rtos-tick", "cycles"), ("unknown", "ns"), ("sample-index", "ns")):
        with pytest.raises(ClockError):
            Clock(domain, "x", unit)
    with pytest.raises(ClockError):
        Clock("cosmic-time", "x", "ns")


def test_clock_field_validation():
    with pytest.raises(ClockError):
        Clock("host-monotonic", "x", "ns", resolution=0.5)
    with pytest.raises(ClockError):
        Clock("host-monotonic", "x", "ns", resolution=0)
    with pytest.raises(ClockError):
        Clock("host-monotonic", "bad scope", "ns")
    with pytest.raises(ClockError):
        Clock("host-monotonic", "x", "ns", epoch=-1)
    with pytest.raises(ClockError):
        Clock("host-monotonic", "x", "ns", wraps_at=2 ** 32)
    with pytest.raises(ClockError):
        Clock("unknown", "machine", "none")
    exact = Clock("renode-virtual", "machine-0", "ps", resolution=Fraction(1, 3))
    assert exact.resolution == Fraction(1, 3)
    cyc = Clock("target-cycle", "dwt", "cycles", wraps_at=2 ** 32)
    assert cyc.label() == "target-cycle[dwt]#0 (cycles)" and not Clock.unknown().known
    assert not Clock("host-wallclock", "host", "ns").orderable and not Clock.unknown().orderable
    with pytest.raises(ClockError):
        cyc.check(2 ** 32)
    with pytest.raises(ClockError):
        Clock.unknown().check(0)


@pytest.mark.parametrize("value", [-1, 2 ** 64, True, 1.0, None, "1"])
def test_check_timestamp_rejects_non_u64(value):
    with pytest.raises(ClockError):
        check_timestamp(value)


def test_large_timestamps_compare_exactly():
    host = clock()
    assert check_timestamp(2 ** 64 - 1) == 2 ** 64 - 1
    assert compare(host, 2 ** 64 - 1, host, 2 ** 64 - 2) == 1
    assert compare(host, 2 ** 53 + 1, host, 2 ** 53) == 1
    assert compare(host, 7, host, 7) == 0


def test_cross_domain_comparison_is_refused():
    host, renode = clock(), Clock("renode-virtual", "machine-0", "ns")
    assert not comparable(host, renode)
    with pytest.raises(ClockMismatch):
        compare(host, 5, renode, 5)
    with pytest.raises(ClockMismatch):
        compare(host, 5, clock(scope="other"), 5)
    with pytest.raises(ClockMismatch):
        compare(host, 5, host.at_epoch(1), 5)
    wall = Clock("host-wallclock", "host", "ns")
    with pytest.raises(ClockMismatch):
        compare(wall, 1, wall, 2)
    machine0, machine1 = Clock("renode-virtual", "m0", "ps"), Clock("renode-virtual", "m1", "ps")
    assert not comparable(machine0, machine1)


# ---------------------------------------------------------------- wraparound


def test_unwrap_with_a_proven_step_bound():
    raw = Clock("target-cycle", "dwt", "cycles", wraps_at=2 ** 32)
    unwrap = Unwrapper(raw, max_step=1000)
    values = [unwrap.feed(v) for v in (2 ** 32 - 500, 2 ** 32 - 1, 200, 900)]
    assert [v.value for v in values] == [2 ** 32 - 500, 2 ** 32 - 1, 2 ** 32 + 200, 2 ** 32 + 900]
    assert all(v.proven and not v.discontinuity and v.epoch == 0 for v in values)
    jump = unwrap.feed(900 + 5000)
    assert jump.discontinuity and jump.epoch == 1 and jump.value == 5900


def test_unwrap_without_proof_keeps_raw_values_and_starts_epochs():
    raw = Clock("rtos-tick", "freertos", "ticks", wraps_at=2 ** 16)
    unwrap = Unwrapper(raw)
    first, second, wrapped = unwrap.feed(65000), unwrap.feed(65500), unwrap.feed(10)
    assert (first.value, second.value) == (65000, 65500) and not second.proven
    assert wrapped.discontinuity and wrapped.epoch == 1 and wrapped.value == 10
    assert unwrap.reset() == 2 and unwrap.feed(3).epoch == 2


def test_unwrapper_refuses_unprovable_setups():
    with pytest.raises(ClockError):
        Unwrapper(clock())
    raw = Clock("target-cycle", "dwt", "cycles", wraps_at=256)
    with pytest.raises(ClockError):
        Unwrapper(raw, max_step=256)
    with pytest.raises(ClockError):
        Unwrapper(raw).feed(256)


# ---------------------------------------------------------------- mappings

RENODE = Clock("renode-virtual", "machine-0", "ps")
HOST = clock(scope="forgem-process")


def _mapping(**changes):
    fields = dict(mapping_id="m-0", source=RENODE, target=HOST, model="linear",
                  segments=(Segment(0, 10 ** 12, Fraction(1000), Fraction(1, 1000)),),
                  anchors=(Anchor(0, 1000, 990, 1010), Anchor(10 ** 9, 1001000)),
                  uncertainty=20, method="test-authored anchors", inputs=("fixture",),
                  assumptions=("constant rate",))
    fields.update(changes)
    return ClockMapping(**fields)


def test_mapping_keeps_the_original_and_is_exact():
    aligned = _mapping().map(RENODE, 3 * 10 ** 9 + 1)
    assert aligned.original_clock == RENODE and aligned.original_t == 3 * 10 ** 9 + 1
    assert aligned.clock == HOST and aligned.value == Fraction(1000) + Fraction(3 * 10 ** 9 + 1, 1000)
    assert aligned.uncertainty == 20 and aligned.mapping_id == "m-0" and aligned.floor == 3001000


def test_mapping_refuses_outside_validity_without_extrapolating():
    mapping = _mapping()
    assert mapping.validity == (0, 10 ** 12)
    with pytest.raises(OutsideValidity):
        mapping.map(RENODE, 10 ** 12)
    with pytest.raises(ClockMismatch):
        mapping.map(RENODE.at_epoch(1), 5)
    with pytest.raises(ClockMismatch):
        mapping.map(HOST, 5)


def test_mapping_validation():
    with pytest.raises(ClockError):
        _mapping(anchors=(Anchor(10 ** 12 + 5, 0),))
    with pytest.raises(ClockError):
        _mapping(anchors=(Anchor(0, 5000),))
    assert _mapping(anchors=(Anchor(0, 5000),), uncertainty=None).uncertainty is None
    with pytest.raises(ClockError):
        _mapping(model="offset")
    with pytest.raises(ClockError):
        _mapping(model="cubic")
    with pytest.raises(ClockError):
        _mapping(inputs=())
    with pytest.raises(ClockError):
        _mapping(anchors=())
    with pytest.raises(ClockError):
        _mapping(target=RENODE)
    with pytest.raises(ClockError):
        _mapping(source=Clock("instruction-order", "cpu0", "ordinal"))
    with pytest.raises(ClockError):
        _mapping(uncertainty=-1)
    with pytest.raises(ClockError):
        Anchor(5, 10, target_before=11)
    with pytest.raises(ClockError):
        Segment(5, 5, 0)
    with pytest.raises(ClockError):
        Segment(0, 5, 0.5)
    with pytest.raises(ClockError):
        Segment(0, 5, 0, rate=0)
    piecewise = _mapping(model="piecewise", uncertainty=None, segments=(
        Segment(0, 100, 0), Segment(100, 200, 100, Fraction(2))), anchors=(Anchor(50, 50),))
    assert piecewise.map(RENODE, 150).value == 200
    with pytest.raises(ClockError):
        _mapping(model="piecewise", segments=(Segment(0, 100, 0), Segment(101, 200, 100)))


# ---------------------------------------------------------------- merge


def _ordered(stream_id, **extra):
    return descriptor(stream_id, time_ordered=True, **extra)


def test_merge_orders_one_shared_clock_and_flags_ties():
    a, b = _ordered("a"), _ordered("b")
    out = list(merge((a, [event(0, 1), event(1, 5), event(2, 9)]), (b, [event(0, 5), event(1, 7)])))
    assert [(m.stream_id, m.item.t, m.unordered) for m in out] == [
        ("a", 1, False), ("a", 5, True), ("b", 5, True), ("b", 7, False), ("a", 9, False)]


def test_merge_refusals():
    with pytest.raises(OrderingRefused):
        merge((descriptor("a"), []), (_ordered("b"), []))
    with pytest.raises(ClockMismatch):
        merge((_ordered("a"), []), (_ordered("b", clock_=Clock("renode-virtual", "m0", "ns")), []))
    with pytest.raises(OrderingRefused):
        list(merge((_ordered("a"), [event(0, None)])))
    with pytest.raises(OrderingRefused):
        list(merge((_ordered("a"), [event(0, 5), event(1, 4)])))
    with pytest.raises(OrderingRefused):
        list(merge((_ordered("a"), [event(0, 5, epoch=1)])))
    later = list(merge((_ordered("a"), [event(0, 5, epoch=1)]), epoch=1))
    assert later[0].item.t == 5
    assert list(merge()) == []


def test_merge_uses_span_start_times():
    a = descriptor("a", time_ordered=True, category="test")
    spans = [Span(0, "test.isr", begin=3, end=9), Span(1, "test.isr", begin=4)]
    assert [m.item.seq for m in merge((a, spans), (_ordered("b"), [event(0, 3)]))] == [0, 0, 1]
