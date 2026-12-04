"""Cutoff-limited scoring views over independently admitted compatibility data."""

import math
import os
import re
from dataclasses import dataclass
from datetime import date, timedelta
from hashlib import sha256
from hmac import digest as keyed_digest
from pathlib import Path
from secrets import token_bytes
from tempfile import mkdtemp

from .._contracts import digest, fields, strict_json
from ..artifacts import (
    ArtifactError,
    FileRecord,
    _check_link,
    _check_paths,
    _directory,
    _invocation,
    _verify_files,
)
from ..finance.model import BASIS, stamp, time_from_record
from ..identity import new_invocation_id
from ..information.contracts import FORECAST_BASIS
from ..market.records import canonical_line
from ..public_data import seal_manifest
from ..technical.compatibility import EXCHANGE, HASHES, SECTORS, Catalogue
from .dataset import LAYOUTS
from .mapping import BASIS_IDENTITY, INDUSTRIES, ROLES
from .verification import NATIVE_TECH, read_layout, reconcile_cell, require, verify_dataset

MANIFEST = "dataset_manifest.json"
CONTRACT = "sdo-integrated-scoring-view-v1"
SCHEMAS = tuple(f"schemas/tvie_{key}.csv" for key in HASHES)
ISSUER = re.compile(r"issuer:(SYN[0-9]{6})")
STATUSES = {"AVAILABLE", "MISSING", "WITHHELD", "INVALID", "NOT_APPLICABLE"}
UNITS = frozenset(
    "ISO-4217 USD USD/share USD_per_share USD_thousands date decimal fraction multiple "
    "points ratio text thousand_shares unspecified".split()
)
BASES = NATIVE_TECH | {
    None,
    BASIS,
    FORECAST_BASIS,
    BASIS_IDENTITY,
    "known-outstanding-shares",
    "public-schedule",
}
REASONS = frozenset(
    "CLASSIFICATION_NOT_REQUIRED DENOMINATOR_DOMAIN INSUFFICIENT_CONTIGUOUS_BARS "
    "MISSING_CONSECUTIVE_QUARTERS MISSING_QUALIFIED_INPUT NO_KNOWN_UPCOMING_SCHEDULE "
    "NO_QUALIFIED_NEXT_QUARTER_PAIR PARENT_VALUE_UNAVAILABLE QUALIFIED TERMINAL_DISTRESS "
    "FORECAST_TARGET_NOT_IMMEDIATE_NEXT_QUARTER MISSING_KNOWN_OUTSTANDING_SHARES "
    "MISSING_OBSERVABLE_PRICE NATIVE_FIELD_UNAVAILABLE MISSING_BAR".split()
)
TARGETS = {"QUARTER", "TTM", "TTM_YOY", "FY0", "FY1", "NTM", "VALUATION"}
INFORMATION = {
    "report": ("target", "period_end_exclusive", "revenue", "net_income"),
    "forecast": ("target", "revenue", "net_income", "basic_eps", "withdrawn"),
    "release": ("target", "actual_at", "observed_at"),
    "schedule": ("target", "planned_at"),
    "revision": ("target", "eps_median_after", "revenue_median_after"),
    "distress": ("occurred_at",),
    "shares": ("effective_at", "amount"),
}
STOCK_CLOCKS = {"close": 0, "stock_available": 20, "fund_available": 25, "evaluation": 30}


def _day(value):
    return type(value) is str and date.fromisoformat(value).isoformat() == value


def _clock(value):
    parsed = time_from_record(value)
    require(stamp(parsed) == value, "Noncanonical observable clock")
    return parsed


def _finite(value):
    return type(value) in (float, int) and math.isfinite(value)


def _records(payload):
    for raw in payload.splitlines(keepends=True):
        record = strict_json(raw)
        require(canonical_line(record) == raw, "Noncanonical observable record")
        yield record


def _read_bytes(root, name, size):
    path = root / name
    for item in (path, *path.parents):
        _check_link(item)
    with path.open("rb") as file:
        return file.read(size + 1)


def _sealed_bytes(root, entry):
    data = _read_bytes(root, entry.path, entry.size)
    require(
        len(data) == entry.size and digest(data) == entry.sha256,
        f"Qualified input bytes changed: {entry.path}",
    )
    return data


@dataclass(frozen=True)
class QualifiedCompatibility:
    """Evaluator-only receipt for the admitted source and its exact byte inventory."""

    root: Path
    source_manifest: bytes
    evaluator_manifest: bytes
    manifest: bytes

    @classmethod
    def admit(cls, root, contracts):
        root = _directory(root)
        source = (root / MANIFEST).read_bytes()
        evaluator = (root / "run_manifest.json").read_bytes()
        manifest, _ = verify_dataset(root, Catalogue.load(contracts))
        ref = cls(
            root,
            source,
            evaluator,
            seal_manifest(
                {key: value for key, value in manifest.items() if key != "manifest_sha256"}
            ),
        )
        ref.check_identity()
        require(source == ref.manifest, "Admission receipt differs from stored source")
        return ref

    def check_identity(self):
        _directory(self.root)
        for name, expected in (
            (MANIFEST, self.source_manifest),
            ("run_manifest.json", self.evaluator_manifest),
        ):
            require(
                _read_bytes(self.root, name, len(expected)) == expected,
                "Qualified source manifest changed",
            )


def _alias(key, dataset, source):
    return keyed_digest(key, f"{CONTRACT}/{dataset}/{source}".encode(), "sha256").hex()


def _project_information(kind, raw, dataset, key):
    if kind == "report":
        raw = raw | {name: raw["income"][name] for name in ("revenue", "net_income")}
    return {
        "kind": kind,
        "source": _alias(key, dataset, raw["record_id"]),
        "issuer_id": raw["issuer_id"],
        "public_at": raw["public_at"],
        **{name: raw[name] for name in INFORMATION[kind]},
    }


def _project_observations(payload, dataset, key):
    for raw in _records(payload):
        yield {
            "identity": raw["identity"],
            "fields": [
                [*item[:6], [_alias(key, dataset, ref) for ref in item[6]], item[7]]
                for item in raw["fields"]
            ],
        }


def _write(stage, entries, name, records):
    path = stage / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(records, bytes):
        records = (records,)
    sha = sha256()
    size = 0
    with path.open("xb") as stream:
        for chunk in records:
            stream.write(chunk)
            sha.update(chunk)
            size += len(chunk)
    entries.append(FileRecord(name, size, sha.hexdigest()))


def handoff(
    ref, contracts, destination, *, treatment, cutoff, sessions=1, dataset_id=None, lineage_key=None
):
    """Copy a bounded selection, exposing neither the source path nor the treatment label."""
    ref.check_identity()
    limit = _clock(cutoff)
    require(type(sessions) is int and sessions > 0, "Expected a positive session count")
    dataset = _invocation(dataset_id if dataset_id is not None else new_invocation_id())
    key = token_bytes(32) if lineage_key is None else lineage_key
    require(type(key) is bytes and len(key) == 32, "Expected a private lineage key")
    root = _directory(destination)
    target = root / dataset
    require(not os.path.lexists(target), "Scoring view already exists")
    source = strict_json(ref.manifest)
    snapshots = [
        row
        for row in source["snapshot_metadata"]
        if row["treatment"] == treatment and row["evaluation"] <= cutoff
    ][-sessions:]
    require(snapshots and snapshots[-1]["evaluation"] == cutoff, "No matching completed cutoff")
    entries = {row["path"]: FileRecord(**row) for row in source["files"]}
    stage = Path(mkdtemp(prefix=".handoff-", dir=root))
    inventory = []
    issuers = set()
    metadata = []
    for name in SCHEMAS:
        _write(stage, inventory, name, (Path(contracts) / Path(name).name).read_bytes())
    for entry in snapshots:
        selected = {key: entry[key] for key in ("date", "mic", *STOCK_CLOCKS)}
        metadata.append(selected)
        for layout in LAYOUTS:
            prefix = f"{entry['prefix']}/{layout}"
            public = f"inputs/{selected['date']}/{layout}"
            csv_bytes = _sealed_bytes(ref.root, entries[f"{prefix}.csv"])
            _write(stage, inventory, public + ".csv", csv_bytes)
            observed = _sealed_bytes(ref.root, entries[f"{prefix}.jsonl"])

            def rows():
                for row in _project_observations(observed, dataset, key):
                    if layout == "stock":
                        issuers.add("issuer:" + row["identity"].split(":")[1])
                    yield canonical_line(row)

            _write(stage, inventory, public + ".jsonl", rows())

    def information():
        for kind in sorted(INFORMATION):
            item = entries.get(f"information/{kind}.jsonl")
            if item is not None:
                payload = _sealed_bytes(ref.root, item)
                for row in _records(payload):
                    if row["issuer_id"] in issuers and _clock(row["public_at"]) <= limit:
                        yield canonical_line(_project_information(kind, row, dataset, key))

    _write(stage, inventory, "information.jsonl", information())
    payload = {
        "contract": CONTRACT,
        "schema_version": 1,
        "dataset_id": dataset,
        "cutoff": cutoff,
        "sessions": metadata,
        "files": [entry.as_dict() for entry in sorted(inventory, key=lambda entry: entry.path)],
    }
    (stage / MANIFEST).write_bytes(seal_manifest(payload))
    _verify_view(stage, expected_id=dataset)
    require(not os.path.lexists(target), "Scoring view already exists")
    stage.rename(target)
    return target


def _validate_cell(native, physical, column, symbol, snapshot, parent):
    require(type(native) is list and len(native) == 8, "Unexpected observable field shape")
    value, status, reason, unit, basis, clock, refs, target = native
    supported = f"UNSUPPORTED_{column['canonical_binding'].upper()}"
    require(
        status in STATUSES
        and (reason in REASONS or reason in (None, supported))
        and unit in UNITS
        and basis in BASES
        and type(refs) is list,
        "Unapproved observable field metadata",
    )
    for ref in refs:
        require(
            type(ref) is str and re.fullmatch(r"[0-9a-f]{64}", ref), "Non-opaque source reference"
        )
    if clock is not None:
        require(_clock(clock) <= _clock(snapshot["evaluation"]), "Future observable clock")
    if type(target) is list:
        require(all(_day(item) for item in target), "Invalid forecast target")
    elif target is not None:
        require(
            type(target) is str and (target in TARGETS or _day(target)), "Invalid observable target"
        )
    if value is not None and column["adapter_kind"] == "text":
        key = column["canonical_binding"]
        labels = {
            "listing_symbol": {symbol},
            "name": {f"Fictional {symbol} generic operating company", f"Synthetic {symbol} role"},
            "listing_exchange": {EXCHANGE[snapshot["mic"]]},
            "sector_factset": set(SECTORS.values()),
            "industry_factset": set(INDUSTRIES.values()),
        }
        permitted = (
            value == "USD"
            if key.startswith("currency.")
            else _day(value)
            if key in {"annual", "current", "earnings_date"}
            else value in labels.get(key, set())
        )
        require(permitted, "Unapproved observable text")
    reconcile_cell(physical, native, column, parent, snapshot)


def _validate_session(root, snapshot, catalogue, entries, observe):
    path = f"inputs/{snapshot['date']}"
    issuers = set()
    for layout in LAYOUTS:
        rows = read_layout(
            _sealed_bytes(root, entries[f"{path}/{layout}.csv"]), catalogue.headers[layout]
        )
        seen = set()
        for physical, row in zip(
            rows, _records(_sealed_bytes(root, entries[f"{path}/{layout}.jsonl"])), strict=True
        ):
            fields(row, {"identity", "fields"})
            symbol = physical[0]
            if layout == "stock":
                issuer = f"issuer:{symbol}"
                require(ISSUER.fullmatch(issuer), "Not an eligible fictional issuer")
                expected = f"listing:{symbol}:{snapshot['mic']}"
                issuers.add(issuer)
            else:
                require(symbol in ROLES, "Unknown fictional proxy")
                expected = f"fund:{symbol}"
            require(
                row["identity"] == expected and symbol not in seen, "Invalid observable identity"
            )
            seen.add(symbol)
            prior = {}
            for column, native, cell in zip(
                catalogue.mappings[layout], row["fields"], physical, strict=True
            ):
                key = column["canonical_binding"]
                _validate_cell(native, cell, column, symbol, snapshot, prior.get(key[9:]))
                prior[key] = cell
            if observe is not None and layout == "stock":
                observe(snapshot, catalogue.mappings[layout], row)
        require(
            bool(seen) and (layout == "stock" or seen == set(ROLES)), "Incomplete observable layout"
        )
    return issuers


def _validate_information(root, issuers, cutoff, entry):
    seen = set()
    for row in _records(_sealed_bytes(root, entry)):
        kind = row["kind"]
        fields(row, {"kind", "source", "issuer_id", "public_at", *INFORMATION[kind]})
        require(
            row["issuer_id"] in issuers
            and _clock(row["public_at"]) <= cutoff
            and re.fullmatch(r"[0-9a-f]{64}", row["source"])
            and row["source"] not in seen,
            "Invalid or future published information",
        )
        seen.add(row["source"])
        for key in INFORMATION[kind]:
            value = row[key]
            if key in {"target", "period_end_exclusive"}:
                require(_day(value), "Invalid published period")
            elif key.endswith("_at"):
                timestamp = _clock(value)
                if key != "planned_at":
                    require(timestamp <= cutoff, "Future information detail")
            elif key == "withdrawn":
                require(type(value) is bool, "Invalid forecast withdrawal")
            else:
                require(
                    _finite(value) or (kind == "forecast" and row["withdrawn"] and value is None),
                    "Invalid published numeric value",
                )


def _verify_view(root, *, expected_id, observe=None):
    root = _directory(root)
    path = root / MANIFEST
    _check_link(path)
    payload = path.read_bytes()
    manifest = strict_json(payload)
    fields(
        manifest,
        {
            "contract",
            "schema_version",
            "dataset_id",
            "cutoff",
            "sessions",
            "files",
            "manifest_sha256",
        },
    )
    body = {key: value for key, value in manifest.items() if key != "manifest_sha256"}
    require(
        seal_manifest(body) == payload
        and manifest["contract"] == CONTRACT
        and type(manifest["schema_version"]) is int
        and manifest["schema_version"] == 1
        and _invocation(manifest["dataset_id"]) == expected_id,
        "Incompatible or unsealed scoring view",
    )
    cutoff = _clock(manifest["cutoff"])
    allowed = {"information.jsonl", *SCHEMAS}
    last = ""
    for row in manifest["sessions"]:
        fields(row, {"date", "mic", *STOCK_CLOCKS})
        close = _clock(row["close"])
        require(
            _day(row["date"])
            and last < row["date"]
            and row["mic"] in EXCHANGE
            and close.date().isoformat() == row["date"]
            and _clock(row["evaluation"]) <= cutoff,
            "Future or unordered scoring snapshot",
        )
        for key, offset in STOCK_CLOCKS.items():
            require(_clock(row[key]) == close + timedelta(minutes=offset), "Invalid session clock")
        last = row["date"]
        allowed.update(
            f"inputs/{last}/{layout}.{ext}" for layout in LAYOUTS for ext in ("csv", "jsonl")
        )
    require(last and row["evaluation"] == manifest["cutoff"], "Missing selected cutoff")
    entries = [FileRecord(**item) for item in manifest["files"]]
    _check_paths(entry.path for entry in entries)
    require([entry.path for entry in entries] == sorted(allowed), "Unexpected scoring-view files")
    _verify_files(root, entries, ignored=MANIFEST)
    catalogue = Catalogue.load(root / "schemas")
    issuers = set()
    index = {entry.path: entry for entry in entries}
    for row in manifest["sessions"]:
        issuers.update(_validate_session(root, row, catalogue, index, observe))
    _validate_information(root, issuers, cutoff, index["information.jsonl"])
    return manifest


def verify_view(root, *, observe=None):
    """Reopen and independently verify exactly the scoped observable files."""
    root = Path(root)
    try:
        return _verify_view(root, expected_id=_invocation(root.name), observe=observe)
    except (KeyError, ValueError, TypeError, OSError, AttributeError, OverflowError) as exc:
        if isinstance(exc, ArtifactError):
            raise
        raise ArtifactError(f"Invalid scoring view: {exc}") from exc
