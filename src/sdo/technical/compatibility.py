"""Exact, scoped stock and ETF TVIE compatibility CSV serialization."""

import csv
import io
import math
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from .indicators import FIELDS
from .inputs import AVAILABLE, INVALID, MISSING, NOT_APPLICABLE, WITHHELD, ObservationError, stamp

HASHES = {
    "stock_headers": "3047cb2be7f64490657a79080b49537b4fb492fa1f1bcdaf9a0b83d21a3f964e",
    "etf_headers": "3f1d605e43916780f11a21f5279233644ab3f3e923d1ec8ab0963df24ae8aa7c",
    "field_mapping": "b17082617a12e118ae973dc4c11306528101e99f94d41008adaf50a22a07abfa",
}
EXCHANGE = {"XNYS": "NYSE", "XNAS": "NASDAQ", "ARCX": "NYSE Arca"}
# Generic fixture labels from audited DATA-01 db19b73, not inferred classifications.
SECTORS = {
    "XLK": "Technology Services",
    "XLF": "Finance",
    "XLE": "Energy Minerals",
    "XLV": "Health Technology",
    "XLI": "Producer Manufacturing",
    "XLY": "Consumer Durables",
    "XLP": "Consumer Non-Durables",
    "XLC": "Communications",
    "XLB": "Non-Energy Minerals",
    "XLU": "Utilities",
    "XLRE": "Finance",
}


@dataclass(frozen=True, slots=True)
class Catalogue:
    mappings: dict
    headers: dict

    @classmethod
    def load(cls, directory):
        paths = {}
        for key, expected in HASHES.items():
            content = (Path(directory) / f"tvie_{key}.csv").read_bytes()
            if sha256(content).hexdigest() != expected:
                raise ObservationError(f"Unapproved compatibility contract: {key}")
            paths[key] = content.decode("utf-8")
        fields = list(csv.DictReader(io.StringIO(paths["field_mapping"], newline="")))
        layouts = {}
        headers = {}
        for kind, width in (("stock", 113), ("etf", 20)):
            (header,) = csv.reader(io.StringIO(paths[f"{kind}_headers"], newline=""))
            selected = tuple(row for row in fields if row["layout"] == kind)
            if (
                len(header) != width
                or [row["ordinal"] for row in selected] != [str(n) for n in range(1, width + 1)]
                or [row["physical_header"] for row in selected] != header
            ):
                raise ObservationError("Mapping and header order or widths disagree")
            headers[kind], layouts[kind] = tuple(header), selected
        return cls(layouts, headers)


def _numeric(value, kind):
    scaled = 100 * value if kind == "rate" else value
    if not math.isfinite(scaled):
        return None
    return format(scaled, ".15g")


def export_snapshot(snapshot, catalogue, *, cutoff=None):
    """Return stock/ETF bytes and a per-field availability receipt at the chosen cutoff."""
    cutoff = snapshot.evaluation_at if cutoff is None else cutoff
    output = {}
    receipt = {
        "serialization": "sdo-tvie-technical-v1",
        "world_id": snapshot.world,
        "session_date": snapshot.session.date.isoformat(),
        "evaluated_at": stamp(cutoff),
        "layouts": {},
    }
    for layout, entity_kind in (("stock", "listing"), ("etf", "fund")):
        counts = [Counter() for _ in catalogue.headers[layout]]
        sink = io.StringIO(newline="")
        writer = csv.writer(sink, lineterminator="\r\n")
        writer.writerow(catalogue.headers[layout])
        rows = 0
        mappings = catalogue.mappings[layout]
        for i, entity in enumerate(snapshot.entities):
            if entity.kind != entity_kind:
                continue
            rows += 1
            symbol = entity.symbol if entity_kind == "listing" else entity.entity_id.split(":")[1]
            description = (
                entity.description
                if entity.description.startswith(("Synthetic", "Fictional"))
                else "Fictional " + entity.description
            )
            if entity_kind == "fund":
                description = f"Synthetic {symbol} role"
            identity = {
                "listing_symbol": symbol,
                "name": description,
                "listing_exchange": EXCHANGE.get(snapshot.session.mic),
                "sector_factset": SECTORS.get(entity.sector_id.split(":")[1])
                if entity.sector_id
                else None,
            }
            cells = {}
            for pos, entry in enumerate(mappings):
                key, stage, kind = (
                    entry[x] for x in ("canonical_binding", "proposed_stage", "adapter_kind")
                )
                reason = None
                if stage in {"INTEGRATED", "WITHHELD"}:
                    value, status, reason = None, WITHHELD, "OUTSIDE_TECHNICAL_PROFILE"
                elif stage == "COMPANION":
                    parent = key.removeprefix("currency.")
                    value, status, reason = (
                        ("USD", AVAILABLE, None)
                        if cells.get(parent) is not None
                        else (
                            None,
                            MISSING,
                            "PARENT_VALUE_UNAVAILABLE",
                        )
                    )
                elif key in identity:
                    value = identity[key]
                    status, reason = (
                        (AVAILABLE, None) if value else (MISSING, "CLASSIFICATION_UNAVAILABLE")
                    )
                elif key in FIELDS:
                    value, status, reason = snapshot.value_status(i, key, cutoff)
                    if value is not None:
                        value = _numeric(value, kind)
                        if value is None:
                            status, reason = INVALID, "SERIALIZED_NUMERIC_DOMAIN"
                else:
                    value, status, reason = None, NOT_APPLICABLE, "FIELD_UNSUPPORTED"
                cells[key] = value
                counts[pos][status if reason is None else f"{status}:{reason}"] += 1
            writer.writerow(cells[entry["canonical_binding"]] for entry in mappings)
        output[layout] = sink.getvalue().encode("utf-8")
        receipt["layouts"][layout] = {
            "rows": rows,
            "width": len(mappings),
            "fields": [
                {
                    "header": row["physical_header"],
                    "field": row["canonical_binding"],
                    "stage": row["proposed_stage"],
                    "counts": dict(count),
                }
                for row, count in zip(mappings, counts, strict=True)
            ],
        }
    return output, receipt
