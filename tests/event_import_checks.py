"""Independent comparisons with raw ADR 0011 evidence, for test-authored runs only."""

import hashlib
import json

from forgem.core.event_import import ArtifactImporter
from forgem.core.events import ConsumerPolicy, Delivery, EventSession
from forgem.core.uartstore import read_uart


def import_and_collect(store, info, artifact):
    with EventSession(info.record_id) as session:
        importer = ArtifactImporter(store, info.record_id, artifact["id"], session)
        subscription = session.subscribe([artifact["id"]], ConsumerPolicy.LOSSLESS)
        report = importer.run()
        items = [entry.item for entry in subscription.get_batch(10000, timeout=0) if isinstance(entry, Delivery)]
        print(json.dumps({"kind": artifact["kind"], "format": importer.writer.descriptor.payload_schema.name,
                          "clock": importer.writer.descriptor.clock.domain.value,
                          "shape": importer.writer.descriptor.shape.value,
                          "provenance": importer.writer.descriptor.provenance.semantic.value,
                          "parsed_records": report.records_read, "source_dropped_bytes": report.source_dropped_bytes,
                          "source_loss": report.status.source_loss, "complete": report.complete,
                          "issues": [issue.value for issue in report.issues]}))
        assert report.status.balanced()
        return report, items


def verify_binary_import(store, info, artifact, expected):
    with store.open_verified_artifact(info.record_id, artifact["id"], 64 << 20) as (_, handles):
        data = next(handle.read() for name, handle in handles.items() if name.endswith(".bin"))
        index = next(handle.read() for name, handle in handles.items() if name.endswith(".idx"))
    checked = read_uart(data, index)
    report, events = import_and_collect(store, info, artifact)
    assert report.complete and len(events) == len(checked.chunks)
    assert [(event.seq, event.payload["offset"], event.payload["length"], event.t) for event in events] == [
        (chunk.seq, chunk.offset, chunk.length, chunk.t_ns) for chunk in checked.chunks]
    reconstructed = b"".join(data[event.payload["offset"]:event.payload["offset"] + event.payload["length"]]
                             for event in events)
    assert reconstructed == expected
    print("byte-exact independent reference:", len(reconstructed), hashlib.sha256(reconstructed).hexdigest())
