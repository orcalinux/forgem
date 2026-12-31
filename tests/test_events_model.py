"""EVT-01 M4.1: typed item shapes, descriptors, validation and reserved semantics
(EVT-AC1, AC2, AC3, AC8).  All data is test-authored and deterministic."""

from __future__ import annotations

import dataclasses
import random
import sys
from array import array
from fractions import Fraction
from types import MappingProxyType

import pytest

sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from event_fixtures import SESSION, clock, descriptor, event, provenance  # noqa: E402

from forgem.core import records
from forgem.core.events import (
    EVT_SCHEMA, ArtifactRef, BulkBlock, Clock, ClockError, Column, DescriptorRefused, Domain,
    Event, ItemInvalid, Provenance, ProvenanceClass, Quality, RejectReason, SampledSeries, Shape,
    Span, StreamLimits, TransitionSeries, UnsupportedSchema, freeze_payload, schema_status,
    semantic_violation)
from forgem.core.events import model


def _reason(fn) -> RejectReason:
    with pytest.raises(ItemInvalid) as info:
        fn()
    return info.value.reason


# ---------------------------------------------------------------- shapes


def test_all_five_shapes_construct_and_are_immutable():
    times = Column.of("Q", [10, 20, 30])
    items = [
        Event(0, "test.tick", {"a": [1, 2]}, t=5),
        Span(1, "test.isr", begin=5, end=9),
        SampledSeries(2, "signal.sample", ("pa5", "pa6"),
                      (Column.of("B", [0, 1, 1]), Column.of("B", [1, 1, 0])), times=times),
        TransitionSeries(3, "signal.edge", "pa5", times, Column.of("B", [0, 1, 0])),
        BulkBlock(4, "trace.segment", "renode-trace.trace", offset=0, length=64, item_count=8),
    ]
    assert [i.shape for i in items] == list(Shape)
    for item in items:
        assert item.nbytes >= model.ITEM_OVERHEAD
        with pytest.raises(dataclasses.FrozenInstanceError):
            item.seq = 99
    assert items[2].units == 3 and items[3].units == 3 and items[0].units == 1


def test_payload_is_deep_frozen_and_copied():
    raw = bytearray(b"\x00\xff")
    nested = {"list": [1, {"k": raw}]}
    item = Event(0, "test.tick", nested)
    raw[0] = 7
    nested["list"].append(3)
    assert isinstance(item.payload, MappingProxyType)
    assert item.payload["list"] == (1, MappingProxyType({"k": b"\x00\xff"}))
    with pytest.raises(TypeError):
        item.payload["new"] = 1


@pytest.mark.parametrize("payload, reason", [
    (object(), RejectReason.PAYLOAD),
    (float("nan"), RejectReason.PAYLOAD),
    (float("inf"), RejectReason.PAYLOAD),
    (2 ** 64, RejectReason.PAYLOAD),
    (-(2 ** 63) - 1, RejectReason.PAYLOAD),
    ("\ud800", RejectReason.PAYLOAD),
    ({1: "x"}, RejectReason.PAYLOAD),
    ({"": "x"}, RejectReason.PAYLOAD),
    ({1, 2}, RejectReason.PAYLOAD),
])
def test_unsupported_payloads_are_rejected(payload, reason):
    assert _reason(lambda: Event(0, "test.tick", payload)) is reason


def test_payload_depth_and_size_caps():
    deep = 1
    for _ in range(model.MAX_DEPTH + 1):
        deep = [deep]
    assert _reason(lambda: Event(0, "test.tick", deep)) is RejectReason.PAYLOAD
    with pytest.raises(ItemInvalid) as info:
        freeze_payload(list(range(100)), max_elements=50)
    assert info.value.reason is RejectReason.SIZE
    with pytest.raises(ItemInvalid):
        freeze_payload(b"x" * 1000, max_bytes=100)
    frozen, elements, nbytes = freeze_payload([1, "a", b"b"])
    assert frozen == (1, "a", b"b") and elements == 4 and nbytes > 0


@pytest.mark.parametrize("scalar", [-(2 ** 63), 2 ** 64 - 1, 0, -0.5, 1.0])
def test_immutable_sample_pair_uses_the_same_accounting_as_recursive_validation(scalar):
    pair = ("channel-µ", scalar)
    frozen, elements, nbytes = freeze_payload(pair)
    assert frozen is pair and elements == 3
    assert nbytes == sum(sys.getsizeof(value) for value in (pair, *pair))
    assert freeze_payload(pair, max_elements=3, max_bytes=nbytes) == (frozen, elements, nbytes)
    assert _reason(lambda: freeze_payload(pair, max_elements=2)) is RejectReason.SIZE
    assert _reason(lambda: freeze_payload(pair, max_bytes=nbytes - 1)) is RejectReason.SIZE


@pytest.mark.parametrize("pair", [("\ud800", 1), ("channel", float("nan")), ("channel", 2 ** 64)])
def test_immutable_sample_pair_rejects_invalid_values(pair):
    assert _reason(lambda: freeze_payload(pair)) is RejectReason.PAYLOAD


@pytest.mark.parametrize("t", [-1, 2 ** 64, True, 1.0, "5"])
def test_timestamps_must_be_u64_ints(t):
    assert _reason(lambda: Event(0, "test.tick", t=t)) is RejectReason.CLOCK


def test_timestamps_keep_full_u64_precision():
    item = Event(0, "test.tick", t=2 ** 64 - 1, t_window=(2 ** 63, 2 ** 64 - 1))
    assert item.t == 18446744073709551615 and item.start_time == item.t
    assert Event(1, "test.tick").t is None and Event(1, "test.tick").start_time is None


def test_event_field_validation():
    assert _reason(lambda: Event(0, "Bad Type")) is RejectReason.SCHEMA
    assert _reason(lambda: Event(-1, "test.tick")) is RejectReason.PAYLOAD
    assert _reason(lambda: Event(0, "test.tick", t_window=(5, 4))) is RejectReason.CLOCK
    assert _reason(lambda: Event(0, "test.tick", observed_times=((Clock.unknown(), 1),))) is RejectReason.CLOCK
    assert _reason(lambda: Event(0, "test.tick", quality="estimated")) is RejectReason.SCHEMA
    assert _reason(lambda: Event(0, "test.tick", quality="great")) is RejectReason.SCHEMA
    assert _reason(lambda: Event(0, "test.tick", correlation=("../x",))) is RejectReason.PAYLOAD
    assert _reason(lambda: Event(0, "test.tick", epoch=-1)) is RejectReason.CLOCK
    ok = Event(0, "test.tick", quality="estimated", quality_note="rate assumed constant",
               observed_times=((clock("host-wallclock", "host"), 1_700_000_000_000_000_000),),
               correlation=("gdb-stop-3",))
    assert ok.quality is Quality.ESTIMATED and ok.correlation == ("gdb-stop-3",)


def test_span_bounds():
    assert Span(0, "test.isr", begin=None, end=7).start_time == 7
    assert Span(0, "test.isr").times == ()
    assert _reason(lambda: Span(0, "test.isr", begin=9, end=8)) is RejectReason.CLOCK


def test_column_validation():
    col = Column.of("H", [1, 2, 3, 4], width=2)
    assert len(col) == 2 and col.view().readonly and list(col.view()) == [1, 2, 3, 4]
    assert _reason(lambda: Column("Z", b"")) is RejectReason.PAYLOAD
    assert _reason(lambda: Column("I", b"\x00" * 3)) is RejectReason.PAYLOAD
    assert _reason(lambda: Column.of("B", [256])) is RejectReason.PAYLOAD
    assert _reason(lambda: Column.of("d", [1.0, float("nan")])) is RejectReason.PAYLOAD
    assert _reason(lambda: Column("B", "text")) is RejectReason.PAYLOAD
    source = bytearray(b"\x01\x02")
    copied = Column("B", source)
    source[0] = 9
    assert copied.data == b"\x01\x02"


def test_sampled_series_validation():
    a, b = Column.of("B", [0, 1]), Column.of("B", [1])
    assert _reason(lambda: SampledSeries(0, "s.x", ("a", "b"), (a, b))) is RejectReason.PAYLOAD
    assert _reason(lambda: SampledSeries(0, "s.x", ("a", "a"), (a, a))) is RejectReason.PAYLOAD
    assert _reason(lambda: SampledSeries(0, "s.x", ("a",), (a,), times=Column.of("Q", [5, 4]))) \
        is RejectReason.TIME_ORDER
    assert _reason(lambda: SampledSeries(0, "s.x", ("a",), (a,), times=Column.of("I", [1, 2]))) \
        is RejectReason.CLOCK
    assert _reason(lambda: SampledSeries(0, "s.x", ("a",), (a,), times=Column.of("Q", [1, 2]), t_end=1)) \
        is RejectReason.CLOCK
    assert _reason(lambda: SampledSeries(2 ** 64 - 1, "s.x", ("a",), (a,))) is RejectReason.PAYLOAD
    series = SampledSeries(7, "s.x", ("a",), (a,))
    assert series.units == 2 and series.start_time is None


def test_transition_series_supports_wide_and_four_state_values():
    times = Column.of("Q", [0, 10, 10, 25])
    values = Column.of("Q", [0, 0, 2 ** 64 - 1, 1, 5, 0, 7, 7], width=2)
    mask = Column.of("Q", [0, 0, 0, 0, 1, 0, 0, 0], width=2)
    series = TransitionSeries(0, "signal.bus", "data128", times, values, mask=mask, t_end=40)
    assert len(series) == 4 and series.end_time == 40 and series.elements == 8
    assert _reason(lambda: TransitionSeries(0, "signal.bus", "d", times, values,
                                            mask=Column.of("Q", [0] * 4))) is RejectReason.PAYLOAD
    assert _reason(lambda: TransitionSeries(0, "signal.bus", "d", times, Column.of("B", [1]))) \
        is RejectReason.PAYLOAD


def test_bulk_block_validation():
    assert _reason(lambda: BulkBlock(0, "t.s", "a.bin", 0, 0)) is RejectReason.PAYLOAD
    assert _reason(lambda: BulkBlock(0, "t.s", "../a.bin", 0, 1)) is RejectReason.PAYLOAD
    assert _reason(lambda: BulkBlock(0, "t.s", "a.bin", -1, 1)) is RejectReason.PAYLOAD
    assert _reason(lambda: BulkBlock(0, "t.s", "a.bin", 0, 1, t_last=5)) is RejectReason.CLOCK
    assert _reason(lambda: BulkBlock(0, "t.s", "a.bin", 0, 1, t_first=6, t_last=5)) is RejectReason.CLOCK


# ---------------------------------------------------------------- schema and descriptors


def test_schema_versions():
    assert schema_status(EVT_SCHEMA) == "current" and EVT_SCHEMA == 1
    assert schema_status(2) == "newer"
    for bad in (0, -1, True, "1", 1.0, None):
        assert schema_status(bad) == "invalid"
    with pytest.raises(UnsupportedSchema):
        descriptor(evt_schema=2)
    with pytest.raises(DescriptorRefused):
        descriptor(evt_schema=0)
    assert descriptor().evt_schema == 1


@pytest.mark.parametrize("changes", [
    {"stream_id": "../escape"},
    {"stream_id": "x" * 65},
    {"session_id": ""},
    {"category": "Bad Category"},
    {"shape": "histogram"},
    {"time_ordered": "yes"},
    {"clock_": Clock("host-wallclock", "host", "ns"), "time_ordered": True},
    {"clock_": Clock.unknown(), "time_ordered": True},
    {"clock_": Clock.unknown(), "shape": Shape.TRANSITION_SERIES},
    {"shape": Shape.BULK_BLOCK},
    {"privacy_category": "uart-secrets"},
    {"loss_measurable": False},
    {"loss_measurable": True, "loss_reason": "contradiction"},
    {"loss_measurable": "unknown"},
    {"artifact_refs": (ArtifactRef("uart", "a.bin"), ArtifactRef("uart", "a.bin"))},
    {"artifact_refs": 5},
    {"limits": "big"},
])
def test_invalid_descriptors_are_refused(changes):
    with pytest.raises(DescriptorRefused):
        descriptor(**changes)


def test_stream_limits_bounds():
    with pytest.raises(DescriptorRefused):
        StreamLimits(max_item_bytes=0)
    with pytest.raises(DescriptorRefused):
        StreamLimits(max_block_samples=10 ** 9)


def test_privacy_categories_reuse_adr_0011_and_clock_names_match_records():
    for category in records.CATEGORIES:
        assert descriptor(privacy_category=category).privacy_category == category
    assert set(records.CLOCKS) <= {d.value for d in Domain}


def test_artifact_refs():
    ref = ArtifactRef("uart", "uart-0.bin", sha256="0" * 64)
    assert descriptor(shape=Shape.BULK_BLOCK, artifact_refs=(ref,)).files == {"uart-0.bin"}
    for bad in (dict(kind="uart", file=".."), dict(kind="uart", file="a/b"),
                dict(kind="uart", file="a..b"), dict(kind="uart", file="a", sha256="XYZ")):
        with pytest.raises(DescriptorRefused):
            ArtifactRef(**bad)


# ---------------------------------------------------------------- provenance


def test_provenance_closed_vocabulary_and_represents():
    assert [p.value for p in ProvenanceClass] == [
        "executed", "observed", "sampled", "derived", "imported", "fixture", "annotation"]
    with pytest.raises(DescriptorRefused):
        Provenance("guessed", "x")
    with pytest.raises(DescriptorRefused):
        Provenance("imported", "read from a ReTrace file")
    with pytest.raises(DescriptorRefused):
        Provenance("imported", "x", represents="imported")
    with pytest.raises(DescriptorRefused):
        Provenance("observed", "x", represents="executed")
    imported = Provenance("imported", "ReTrace v5 file", inputs=("renode-trace.trace",),
                          represents="executed")
    assert imported.kind is ProvenanceClass.IMPORTED and imported.semantic is ProvenanceClass.EXECUTED
    assert provenance().kind is ProvenanceClass.FIXTURE


def test_derived_data_lists_inputs_and_assumptions():
    for bad in (dict(), dict(inputs=("a",)), dict(assumptions=("b",))):
        with pytest.raises(DescriptorRefused):
            Provenance("derived", "change detection", **bad)
    with pytest.raises(DescriptorRefused):
        Provenance("imported", "x", represents="derived")
    ok = Provenance("derived", "change detection", inputs=("rtos-current",),
                    assumptions=("a change is reported only when consecutive samples differ",))
    assert ok.inputs == ("rtos-current",)


def test_reserved_scheduler_and_utilization_semantics():
    executed, sampled = frozenset({ProvenanceClass.EXECUTED}), frozenset({ProvenanceClass.SAMPLED})
    assert semantic_violation("rtos.task-switch", executed) is None
    assert semantic_violation("rtos.task-switch", sampled)
    assert semantic_violation("rtos.scheduler.ready", None)
    assert semantic_violation("rtos.current-task.sample", sampled) is None
    assert semantic_violation("rtos.cpu-utilization", sampled)
    assert semantic_violation("rtos.cpu-utilization", None)
    assert semantic_violation("rtos.cpu-utilization", executed) is None
    with pytest.raises(DescriptorRefused):
        descriptor(category="rtos.task-switch", prov=Provenance("sampled", "pxCurrentTCB reads"))
    with pytest.raises(DescriptorRefused):
        descriptor(category="rtos.utilization", prov=provenance("sampled"))
    assert descriptor(category="rtos.task-switch", prov=provenance("executed")).category


# ---------------------------------------------------------------- fuzz


_POOL = [None, True, 0, 1, -1, 2 ** 63, 2 ** 64, -(2 ** 70), 1.5, float("nan"), "", "x", "a.b",
         "\x00", "\ud800", b"", b"\xff" * 3, [], [1, [2]], (), {"k": 1}, {1: 2}, object(),
         Column.of("Q", [1, 2]), Column.of("B", [1]), Fraction(1, 3), ("a", "b"), ("ok",),
         Clock.unknown(), "estimated", "exact", 10 ** 30]
_FIELDS = {
    Event: ("seq", "type", "payload", "t", "epoch", "t_window", "observed_times", "correlation",
            "quality", "quality_note"),
    Span: ("seq", "type", "begin", "end", "payload", "epoch", "correlation", "quality"),
    SampledSeries: ("seq", "type", "channels", "columns", "times", "t_end", "epoch"),
    TransitionSeries: ("seq", "type", "channel", "times", "values", "mask", "t_end"),
    BulkBlock: ("seq", "type", "file", "offset", "length", "item_count", "t_first", "t_last"),
}


_TIMES = Column.of("Q", [1, 2])
_VALID = {
    Event: dict(seq=0, type="test.tick", payload={"a": 1}, t=5),
    Span: dict(seq=0, type="test.isr", begin=1, end=2),
    SampledSeries: dict(seq=0, type="test.s", channels=("a",), columns=(_TIMES,), times=_TIMES),
    TransitionSeries: dict(seq=0, type="test.e", channel="a", times=_TIMES, values=_TIMES),
    BulkBlock: dict(seq=0, type="test.b", file="a.bin", offset=0, length=4),
}


def test_seeded_fuzz_never_raises_an_undefined_exception():
    """Mutate one to three fields of a valid item; every outcome is a valid item or ItemInvalid."""
    rng = random.Random(20261230)
    outcomes = {"ok": 0, "invalid": 0}
    for _ in range(5000):
        cls = rng.choice(list(_FIELDS))
        fields = dict(_VALID[cls])
        for name in rng.sample(_FIELDS[cls], rng.randint(1, 3)):
            fields[name] = rng.choice(_POOL)
        try:
            cls(**fields)
            outcomes["ok"] += 1
        except ItemInvalid as error:
            assert isinstance(error.reason, RejectReason)
            outcomes["invalid"] += 1
    assert outcomes["ok"] > 100 and outcomes["invalid"] > 100, outcomes


def test_seeded_descriptor_fuzz_refuses_cleanly():
    rng = random.Random(4)
    keys = ("stream_id", "session_id", "category", "shape", "time_ordered", "privacy_category",
            "loss_measurable", "loss_reason", "artifact_refs", "evt_schema")
    for _ in range(1500):
        changes = {k: rng.choice(_POOL + list(Shape)) for k in keys if rng.random() < 0.3}
        try:
            descriptor(**changes)
        except DescriptorRefused:
            pass
    assert descriptor(session_id=SESSION).session_id == SESSION


def test_clock_construction_fuzz():
    rng = random.Random(9)
    for _ in range(1500):
        args = [rng.choice(_POOL + [d.value for d in Domain]) for _ in range(3)]
        try:
            Clock(*args, resolution=rng.choice(_POOL), epoch=rng.choice(_POOL))
        except ClockError:
            pass


def test_fixture_events_are_marked_fixture():
    assert event(0, 5).type == "test.tick"
    assert descriptor().provenance.kind is ProvenanceClass.FIXTURE
    assert array("Q").itemsize == 8
