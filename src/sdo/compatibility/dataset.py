"""Stream exact exports and native receipts into a single sealed fictional dataset."""

import csv
import io
import math
from collections import Counter
from datetime import timedelta
from pathlib import Path

from .._contracts import canonical_json, digest
from ..artifacts import ArtifactError, StreamPublication
from ..finance.model import stamp
from ..identity import RunIdentity
from ..information.observations import observation_clocks
from ..public_data import safe_text, seal_manifest
from ..technical.compatibility import HASHES
from .mapping import ROLES, absent, field_rule, value
from .selection import select, sessions, technical_rows

CONTRACT = "sdo-tvie-integrated-v1"
MANIFEST = "dataset_manifest.json"
INFORMATION_KINDS = frozenset(
    {"distress", "forecast", "guidance", "release", "report", "revision", "schedule", "shares"}
)
LAYOUTS = ("stock", "etf")


def rendered(cell, transform):
    if cell.value is None:
        return ""
    if transform in {"usd_if_parent", "text"}:
        safe_text(cell.value)
        return cell.value
    factor = {"multiply_1000": 1000, "multiply_100": 100, "numeric_identity": 1}[transform]
    number = cell.value * factor
    if not math.isfinite(number):
        raise ArtifactError("Compatibility value exceeds the finite decimal domain")
    return format(number, ".15g")


def cell_for(entry, cells):
    key, stage = entry["canonical_binding"], entry["proposed_stage"]
    if stage == "WITHHELD":
        return absent("UNSUPPORTED_" + key.upper().replace(".", "_"), status="WITHHELD")
    if stage == "COMPANION":
        parent = cells.get(key.removeprefix("currency."))
        return (
            value("USD", "ISO-4217", parent.basis, parent.clock, parent.refs, parent.target)
            if parent is not None and parent.value is not None
            else absent("PARENT_VALUE_UNAVAILABLE")
        )
    return cells.get(key, absent("NATIVE_FIELD_UNAVAILABLE"))


def inventory(catalogue):
    result = {}
    for layout in LAYOUTS:
        rows = {}
        for entry in catalogue.mappings[layout]:
            binding = entry["canonical_binding"]
            source, transform, unit, basis = field_rule(entry)
            use = {
                "required_scoring": "assessment input, subject to TVIE gates",
                "diagnostic": "diagnostic/context; no independent score implied",
                "identity": "canonical listing or normalized display identity",
                "context": "imported context; scoring use depends on field",
                "currency_companion": "TVIE companion normalization and matched-currency gates",
            }.get(entry["adapter_role"], "exact-layout field; verify consumer use per binding")
            if binding == "analyst_eps_f":
                use = "raw analyst EPS context; no diluted or adjusted equivalence asserted"
            rows[binding] = entry | {
                "source_field": source,
                "transformation": transform,
                "export_unit": unit,
                "basis": basis,
                "availability_conditions": entry["mapping_or_withholding_rule"],
                "consumer_behavior": use,
                "currency": "USD" if unit and ("USD" in unit or unit == "ISO-4217") else None,
                "support": "WITHHELD" if source is None else "SUPPORTED",
            }
        result[layout] = rows
    return result


def _write_snapshot(out, prefix, catalogue, entities, session, tech, bars, engine, *, funds=None):
    cutoff = session.close_utc + timedelta(minutes=30)
    stock_clock, fund_clock = observation_clocks(session)
    selected = technical_rows(tech, session, cutoff)
    counts = {}
    for layout, kind in zip(LAYOUTS, ("listing", "fund"), strict=True):
        target = f"{prefix}/{layout}.csv"
        native = f"{prefix}/{layout}.jsonl"
        sink = io.StringIO(newline="")
        writer = csv.writer(sink, lineterminator="\r\n")
        writer.writerow(catalogue.headers[layout])
        counts[layout] = {
            entry["canonical_binding"]: Counter() for entry in catalogue.mappings[layout]
        }
        nrows = 0
        for entity in entities:
            if entity.kind != kind:
                continue
            nrows += 1
            eid = entity.entity_id
            cells, context = select(
                engine, entity, session, cutoff, bars.get(eid), selected.get(eid, {})
            )
            physical, records = [], []
            for entry in catalogue.mappings[layout]:
                key = entry["canonical_binding"]
                cell = cell_for(entry, cells)
                physical.append(rendered(cell, field_rule(entry)[1]))
                records.append(cell.record())
                counts[layout][key][
                    cell.status if cell.value is not None else f"{cell.status}:{cell.reason}"
                ] += 1
            writer.writerow(physical)
            out.append(
                native,
                canonical_json(
                    {
                        "identity": eid,
                        "role": entity.sector_id,
                        "context": context,
                        "native_bar": bars.get(eid)
                        if kind == "listing"
                        else (funds or {}).get(eid),
                        "fields": records,
                    }
                )
                + b"\n",
            )
        if not nrows:
            raise ArtifactError("A compatibility snapshot must contain both layouts")
        out.finish(native)
        out.write(target, sink.getvalue().encode("utf-8"))
    return {
        "prefix": prefix,
        "date": session.date.isoformat(),
        "index": session.index,
        "mic": session.mic,
        "close": stamp(session.close_utc),
        "stock_available": stamp(stock_clock),
        "fund_available": stamp(fund_clock),
        "evaluation": stamp(cutoff),
    }, counts


def publish_dataset(parent, catalogue, engine, sources, revision, lock, *, information_source=None):
    """Publish selections over already-generated, admitted native scientific runs.

    A source is (label, public market root, market config, included session indices,
    original public manifest digest). The qualified information engine is shared.
    """
    parent = Path(parent)
    source_identity = {label: checksum for label, _, _, _, checksum in sources}
    config = {
        "contract": CONTRACT,
        "sources": source_identity,
        "information_source": information_source,
        "selection": {label: sorted(indices) for label, _, _, indices, _ in sources},
    }
    identity = RunIdentity(digest(canonical_json(config)), revision, lock)
    initial = inventory(catalogue)
    snapshots = []
    with StreamPublication(parent, identity) as out:
        for label, root, market, indices, _ in sources:
            if not label.isascii() or not label.isalpha():
                raise ArtifactError("Invalid dataset treatment label")
            from ..identity import _SECTOR_ROLES, Entity
            from .selection import by_session

            entities = (
                *market.listings,
                *(
                    Entity(
                        f"fund:{role}",
                        "fund",
                        f"Synthetic {role} role",
                        sector_id=f"sector:{role}" if role in _SECTOR_ROLES else None,
                        exchange_id=f"exchange:{market.experiment.calendar.mic}",
                    )
                    for role in ROLES
                ),
            )
            fund_groups = iter(by_session(root / "native/fund_bars.jsonl"))
            group = next(fund_groups, None)
            for session, tech, bars in sessions(root, market, set(indices)):
                while group is not None and group[0] < session.index:
                    group = next(fund_groups, None)
                if group is None or group[0] != session.index:
                    raise ArtifactError("Benchmark native source is not aligned")
                prefix = f"snapshots/{label}/{session.date.isoformat()}"
                metadata, report = _write_snapshot(
                    out,
                    prefix,
                    catalogue,
                    entities,
                    session,
                    tech,
                    bars,
                    engine,
                    funds={row["fund_id"]: row for row in group[1]},
                )
                snapshots.append(metadata | {"treatment": label})
                for layout, fields in report.items():
                    for key, counts in fields.items():
                        dest = initial[layout][key].setdefault("counts", {})
                        for status, count in counts.items():
                            dest[status] = dest.get(status, 0) + count
            if len([row for row in snapshots if row["treatment"] == label]) != len(indices):
                raise ArtifactError("A requested compatibility session was unavailable")
        if not snapshots:
            raise ArtifactError("No requested compatibility sessions")
        from ..finance.model import time_from_record

        limit = max(row["evaluation"] for row in snapshots)
        records = Counter()
        for payload in engine.tape.at(time_from_record(limit)):
            # Decode the envelope to enforce a deny-by-default set. Store once across snapshots.
            from .._contracts import strict_json

            kind = strict_json(payload)["kind"]
            if kind in INFORMATION_KINDS:
                out.append(f"information/{kind}.jsonl", payload + b"\n")
                records[kind] += 1
        for key in records:
            out.finish(f"information/{key}.jsonl")
        for layout in LAYOUTS:
            for field in initial[layout].values():
                field["populated_rows"] = field["counts"].get("AVAILABLE", 0)
        out.write("coverage.json", canonical_json(initial) + b"\n")
        manifest = {
            **config,
            "schema_version": 1,
            "fictional": True,
            "dataset_id": out.invocation,
            "catalogue": HASHES,
            "roles": list(ROLES),
            "snapshot_metadata": snapshots,
            "information_records": dict(records),
            "files": [out.entries[name].as_dict() for name in sorted(out.entries)],
        }
        out.write(MANIFEST, seal_manifest(manifest))
        return out.publish()
