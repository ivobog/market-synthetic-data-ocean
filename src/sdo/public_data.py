"""Observable-only artifact admission and opaque public dataset seals."""

import csv
import io
import math
import re
from collections import Counter
from itertools import groupby

from ._contracts import canonical_json, digest, fields, integer, iso_date, strict_json
from .artifacts import (
    ArtifactError,
    FileRecord,
    _check_link,
    _check_paths,
    _directory,
    _verify_files,
)
from .calendar import FIRST_DATE, CalendarSpec, SessionCalendar
from .identity import _ENTITY_FIELDS, _entity
from .market.records import SESSIONS
from .technical.compatibility import Catalogue
from .technical.indicators import FIELDS, RETURN_FIELDS
from .technical.inputs import FUND_BASIS, PRICE_BASIS, RETURN_BASIS, parse_stamp, source_id
from .technical.portfolios import FUND_DELAY, STOCK_DELAY

MANIFEST = "dataset_manifest.json"
CONTRACT = "sdo-core-market-public-v1"
ADVERSARIAL_CONTRACT = "sdo-core-market-adversarial-v1"
OBS = "native/technical_observations.jsonl"
REL = "native/relative_performance.jsonl"
_RELATIVE_INPUTS = {*RETURN_FIELDS.values(), "close"}
FUND_QUOTES = "native/fund_quotes.jsonl"
FUND_BARS = "native/fund_bars.jsonl"
MEMBERS = "native/memberships.jsonl"
STATUS = {"AVAILABLE", "MISSING", "INVALID", "CONFLICT", "WITHHELD", "NOT_APPLICABLE"}
_ANCHORS = "window_start window_start_index window_end window_end_index"
_COMMON = "world_id mic session_date session_index"
_SCHEMAS = {
    "native/sessions.jsonl": _COMMON
    + " open_utc close_utc calendar_version regular_session early_close",
    "native/initial_quotes.jsonl": _COMMON
    + " listing_id basis_id currency close status available_at model_version",
    "native/market_bars.jsonl": _COMMON
    + " listing_id basis_id currency status available_at previous_session_date model_version"
    " open high low close volume",
    FUND_QUOTES: _COMMON + " fund_id nav units aum basis_id currency available_at status policy_id",
    FUND_BARS: _COMMON
    + " fund_id previous_session_date basis_id currency range_kind return_basis available_at"
    " status reason_code policy_id units flow flow_status volume volume_status weights_ref"
    " simple_return open high low nav close aum",
    MEMBERS: "world_id portfolio_id listing_id effective_from effective_to session_index known_at"
    " weight_policy_id weight weights_ref previous_close_ref previous_close reason_code",
    OBS: _COMMON
    + " entity_id field_id method_version value status reason_code unit basis_id return_basis"
    " currency calendar_version observed_at available_at "
    + _ANCHORS
    + " valid_support minimum_support source_refs",
    REL: _COMMON
    + " entity_id benchmark_id field_id method_version kind calendar_version "
    + _ANCHORS
    + " stock_basis_id benchmark_basis_id currency return_basis relative_return log_spread unit"
    " source_refs status qualification reason_code available_at",
}
_SCHEMAS = {name: frozenset(f.split()) for name, f in _SCHEMAS.items()}
_UNIVERSE = "native/universe.jsonl"
_SNAP = re.compile(
    r"snapshots/([0-9]{4}-[0-9]{2}-[0-9]{2})/(stocks\.csv|etfs\.csv|observations\.jsonl)"
)
_ID = re.compile(r"world:SYN[A-Z0-9][A-Z0-9_-]*")
_REFERENCE = re.compile(
    r"world:SYN[A-Z0-9_-]+/(?:listing|fund):[A-Z0-9:_-]+/[a-z0-9_-]+/[0-9]{4}-[0-9]{2}-[0-9]{2}"
)
_PRIVATE = re.compile(r"(?:^|[\\/])(?:truth|private|qualification|experiment)(?:[\\/]|$)", re.I)
_KEYS = {
    "native/sessions.jsonl": ("mic",),
    "native/market_bars.jsonl": ("listing_id", "basis_id"),
    "native/initial_quotes.jsonl": ("listing_id", "basis_id"),
    FUND_QUOTES: ("fund_id", "basis_id"),
    FUND_BARS: ("fund_id", "basis_id"),
    MEMBERS: ("portfolio_id", "listing_id"),
    OBS: ("entity_id", "field_id", "observed_at", "method_version"),
    REL: ("entity_id", "benchmark_id", "field_id", "kind"),
    _UNIVERSE: ("entity_id",),
}


def public_path(name):
    return name == _UNIVERSE or name in _SCHEMAS or _SNAP.fullmatch(name) is not None


def safe_text(value):
    if type(value) is str and (
        _PRIVATE.search(value)
        or ".." in value
        or "\\" in value
        or value.startswith("/")
        or re.match(r"^[A-Za-z]:", value)
    ):
        raise ArtifactError("Private or filesystem-like reference in public data")


def seal_manifest(data):
    return canonical_json(data | {"manifest_sha256": digest(canonical_json(data))})


def read_manifest(root, *, adversarial=False):
    root = _directory(root)
    path = root / MANIFEST
    _check_link(path)
    if not path.is_file():
        raise ArtifactError("Public manifest is missing")
    payload = path.read_bytes()
    row = fields(
        strict_json(payload),
        {
            "schema_version",
            "dataset_id",
            "fictional",
            "contract_id",
            "session_range",
            "observation_clocks",
            "price_bases",
            "return_basis",
            "files",
            "manifest_sha256",
        },
    )
    signature = row.pop("manifest_sha256")
    if digest(canonical_json(row)) != signature or payload != seal_manifest(row):
        raise ArtifactError("Public manifest integrity mismatch")
    integer(row["schema_version"], "public schema", 1, 1)
    if (
        row["fictional"] is not True
        or row["contract_id"] != (ADVERSARIAL_CONTRACT if adversarial else CONTRACT)
        or row["return_basis"] != RETURN_BASIS
        or row["price_bases"] != [PRICE_BASIS, FUND_BASIS]
        or type(row["dataset_id"]) is not str
        or not re.fullmatch(r"[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}", row["dataset_id"])
        or row["observation_clocks"] != clocks()
    ):
        raise ArtifactError("Unexpected public contract or metadata")
    dates = fields(row["session_range"], {"start", "end"})
    if iso_date(dates["start"]) > iso_date(dates["end"]):
        raise ArtifactError("Public session range is reversed")
    if type(row["files"]) is not list or not row["files"]:
        raise ArtifactError("Public manifest requires file records")
    entries = []
    for item in row["files"]:
        item = fields(item, {"path", "size", "sha256", "records", "statuses"})
        path = item["path"]
        if type(path) is not str or not public_path(path):
            raise ArtifactError("Unexpected public file path")
        integer(item["records"], "public record count", 0)
        counts = fields(item["statuses"], set(), STATUS)
        if sum(integer(x, "status count", 0) for x in counts.values()) > item["records"]:
            raise ArtifactError("Status count exceeds record count")
        entries.append(FileRecord(path, item["size"], item["sha256"]))
    _check_paths(entry.path for entry in entries)
    names = [entry.path for entry in entries]
    if names != sorted(names):
        raise ArtifactError("Public files must be ordered")
    required = {
        _UNIVERSE,
        "native/sessions.jsonl",
        "native/market_bars.jsonl",
        FUND_BARS,
        MEMBERS,
        OBS,
        REL,
    }
    if not required <= set(names):
        raise ArtifactError("Public dataset is missing required tables")
    snapshots = {}
    for name in names:
        match = _SNAP.fullmatch(name)
        if match:
            day, filename = match.groups()
            iso_date(day)
            if not dates["start"] <= day <= dates["end"]:
                raise ArtifactError("Snapshot falls outside the public manifest range")
            snapshots.setdefault(day, set()).add(filename)
    if not snapshots or any(
        set(files) != {"stocks.csv", "etfs.csv", "observations.jsonl"}
        for files in snapshots.values()
    ):
        raise ArtifactError("Public dataset is missing required snapshot files")
    return row | {"manifest_sha256": signature}, entries


def clocks():
    return {
        "market_bar": "regular-close-utc",
        "stock_minutes_after_close": 20,
        "fund_minutes_after_close": 25,
        "compatibility_minutes_after_close": 30,
    }


def _positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def validate_row(name, row):
    if name == _UNIVERSE:
        kind = row.get("kind")
        if kind not in _ENTITY_FIELDS:
            raise ArtifactError("Unrecognized entity kind")
        extra = {"exchange_mic", "industry_id"} if kind == "listing" else set()
        fields(row, {"world_id", "entity_id", "kind", "description"} | _ENTITY_FIELDS[kind] | extra)
        _entity({k: v for k, v in row.items() if k not in extra | {"world_id"}})
        if extra and (
            row["exchange_mic"] != row["exchange_id"].split(":")[1]
            or row["industry_id"] is not None
        ):
            raise ArtifactError("Conflicting entity identity")
    else:
        fields(row, _SCHEMAS[name])
        integer(row["session_index"], "session index", -10000)
        iso_date(row["effective_from"] if name == MEMBERS else row["session_date"])
    if not _ID.fullmatch(row["world_id"]):
        raise ArtifactError("Invalid public world identity")
    for key, value in row.items():
        if key == "source_refs":
            continue
        if value is not None and type(value) not in (str, int, float, bool):
            raise ArtifactError(f"Unexpected nested public value in {key}")
        if type(value) is float and not math.isfinite(value):
            raise ArtifactError(f"Nonfinite public value in {key}")
        safe_text(value)
    reason = row.get("reason_code")
    if reason is not None and (
        type(reason) is not str or not re.fullmatch(r"[A-Z][A-Z0-9_]*", reason)
    ):
        raise ArtifactError("Unexpected public reason code")
    references = row.get("source_refs", ())
    if name in (REL, OBS) and type(references) is not list:
        raise ArtifactError("Observation references must be a list")
    for ref in references:
        if (
            type(ref) is not str
            or not _REFERENCE.fullmatch(ref)
            or ref.split("/")[0] != row["world_id"]
        ):
            raise ArtifactError("Invalid public source reference")
    if row.get("currency", "USD") != "USD" or row.get("return_basis", RETURN_BASIS) != RETURN_BASIS:
        raise ArtifactError("Invalid public currency or return basis")
    if "basis_id" in row and row["basis_id"] not in (PRICE_BASIS, FUND_BASIS):
        raise ArtifactError("Invalid public price basis")
    if name == REL and (
        row["stock_basis_id"] != PRICE_BASIS or row["benchmark_basis_id"] not in (None, FUND_BASIS)
    ):
        raise ArtifactError("Invalid relative input basis")
    if "status" in row and row["status"] not in STATUS:
        raise ArtifactError("Invalid availability status")
    if row.get("available_at") is not None:
        parse_stamp(row["available_at"])
    if name == OBS:
        if row["field_id"] not in FIELDS:
            raise ArtifactError("Unknown public technical field")
        observed = parse_stamp(row["observed_at"])
        valid = row["status"] == "AVAILABLE"
        if valid and (row["available_at"] is None or parse_stamp(row["available_at"]) > observed):
            raise ArtifactError("Observation predates source availability")
        if (valid and not (type(row["value"]) in (float, int) and math.isfinite(row["value"]))) or (
            not valid and row["value"] is not None
        ):
            raise ArtifactError("Technical value/status mismatch")
        integer(row["minimum_support"], "minimum lookback", 0)
        integer(row["valid_support"], "available lookback", 0)
        if valid and row["field_id"] in ("close", "open", "high", "low") and row["value"] <= 0:
            raise ArtifactError("Invalid numerical denominator")
        if valid and row["valid_support"] < row["minimum_support"]:
            raise ArtifactError("Insufficient lookback")
    if name in ("native/market_bars.jsonl", FUND_BARS) and row["status"] == "AVAILABLE":
        opened, high, low, close = (row[k] for k in ("open", "high", "low", "close"))
        if not all(_positive(x) for x in (opened, high, low, close)) or not (
            low <= min(opened, close) <= max(opened, close) <= high
        ):
            raise ArtifactError("Invalid OHLC domain")
        if name != FUND_BARS:
            integer(row["volume"], "volume", 0, (1 << 63) - 1)
    if name == REL and row["status"] == "AVAILABLE":
        if row["available_at"] is None:
            raise ArtifactError("Missing relative availability")
        if parse_stamp(row["available_at"]).date() < iso_date(row["session_date"]):
            raise ArtifactError("Premature relative availability before its economic session")
        if row["qualification"] != "QUALIFIED" or any(
            type(row[k]) not in (int, float) or not math.isfinite(row[k])
            for k in ("relative_return", "log_spread")
        ):
            raise ArtifactError("Invalid relative return status")


def _sidecar(row, catalogue):
    fields(
        row,
        {
            "serialization",
            "world_id",
            "session_date",
            "evaluated_at",
            "layouts",
            "price_bases",
            "return_basis",
        },
    )
    iso_date(row["session_date"])
    parse_stamp(row["evaluated_at"])
    if (
        not _ID.fullmatch(row["world_id"])
        or row["serialization"] != "sdo-tvie-technical-v1"
        or row["price_bases"] != [PRICE_BASIS, FUND_BASIS]
        or row["return_basis"] != RETURN_BASIS
    ):
        raise ArtifactError("Invalid public observation sidecar")
    for kind, layout in fields(row["layouts"], {"stock", "etf"}).items():
        fields(layout, {"rows", "width", "fields"})
        width = 113 if kind == "stock" else 20
        integer(layout["rows"], "rows", 0)
        integer(layout["width"], "width", width, width)
        if type(layout["fields"]) is not list or len(layout["fields"]) != width:
            raise ArtifactError("Unexpected sidecar field count")
        if catalogue is None:
            raise ArtifactError("Compatibility catalogue is required")
        for field, contract in zip(layout["fields"], catalogue.mappings[kind], strict=True):
            fields(field, {"header", "field", "stage", "counts"})
            if (field["header"], field["field"], field["stage"]) != (
                contract["physical_header"],
                contract["canonical_binding"],
                contract["proposed_stage"],
            ):
                raise ArtifactError("Unexpected public sidecar field mapping")
            if (
                type(field["counts"]) is not dict
                or sum(integer(value, "coverage count", 0) for value in field["counts"].values())
                != layout["rows"]
            ):
                raise ArtifactError("Observation sidecar count mismatch")
            for label in field["counts"]:
                if (
                    not re.fullmatch(r"[A-Z_]+(?::[A-Z_]+)?", label)
                    or label.split(":")[0] not in STATUS
                ):
                    raise ArtifactError("Unexpected sidecar status")


def json_rows(path):
    with path.open("rb") as stream:
        for line in stream:
            row = strict_json(line)
            if type(row) is not dict or line != canonical_json(row) + b"\n":
                raise ArtifactError("Invalid or noncanonical JSONL row")
            yield row


def _table_rows(path, name, sessions, entities, catalogue, *, rows=None):
    seen = set()
    last_index = None
    sidecar = name.endswith("/observations.jsonl")
    for number, row in enumerate(json_rows(path) if rows is None else rows, 1):
        if sidecar:
            _sidecar(row, catalogue)
            if number != 1 or row["session_date"] != name.split("/")[1]:
                raise ArtifactError("Conflicting observation sidecar session")
            yield row
            continue
        if rows is None:
            validate_row(name, row)
        index = row.get("session_index")
        if name not in (_UNIVERSE, "native/sessions.jsonl"):
            session = sessions.get(index)
            if session is None or session["session_date"] != row.get(
                "session_date", row.get("effective_from")
            ):
                raise ArtifactError("Missing or conflicting expected session")
            if session["world_id"] != row["world_id"]:
                raise ArtifactError("Conflicting world identity")
            if name == OBS and row["status"] == "AVAILABLE":
                close = parse_stamp(session["close_utc"])
                delay = FUND_DELAY if row["basis_id"] == FUND_BASIS else STOCK_DELAY
                observed = parse_stamp(row["observed_at"])
                if observed.date() < close.date():
                    raise ArtifactError("Stale observation")
                if observed < close:
                    raise ArtifactError("Forming-session observation")
                if parse_stamp(row["available_at"]) < close + delay:
                    raise ArtifactError("Premature source availability")
                if any(ref.rsplit("/", 1)[-1] > row["session_date"] for ref in row["source_refs"]):
                    raise ArtifactError("Future source reference")
            for key in ("listing_id", "entity_id", "fund_id", "portfolio_id", "benchmark_id"):
                if key in row and row[key] not in entities:
                    raise ArtifactError("Unknown public entity identity")
        elif name == _UNIVERSE:
            entities.add(row["entity_id"])
        else:
            if index in sessions or (last_index is not None and index != last_index + 1):
                raise ArtifactError("Missing or duplicate expected session")
            if row["regular_session"] is not True or parse_stamp(row["open_utc"]) >= parse_stamp(
                row["close_utc"]
            ):
                raise ArtifactError("Invalid regular-session clock")
            sessions[index] = row
        if index != last_index:
            if last_index is not None and (index is None or index <= last_index):
                raise ArtifactError("Out-of-order public session")
            seen.clear()
            last_index = index
        identity = tuple(row[key] for key in _KEYS[name])
        if identity in seen:
            raise ArtifactError("Duplicate public record")
        seen.add(identity)
        yield row


def _scan_table(path, name, sessions, entities, catalogue, *, rows=None):
    counts = Counter()
    number = 0
    for row in _table_rows(path, name, sessions, entities, catalogue, rows=rows):
        number += 1
        if "status" in row:
            counts[row["status"]] += 1
    return number, dict(counts)


def _calendar_for_relative(sessions, scoring_calendar):
    if not sessions:
        raise ArtifactError("Relative observations require public exchange sessions")
    first_index = min(sessions)
    first = sessions[first_index]
    spec = CalendarSpec(
        first["mic"],
        iso_date(first["session_date"]),
        FIRST_DATE,
        iso_date(sessions[max(sessions)]["session_date"]),
        first["calendar_version"],
    )
    if scoring_calendar is None:
        calendar, origin_index = SessionCalendar(spec), first_index
    else:
        # The three admitted venue codes use the same canonical XNYS session schedule.
        calendar = scoring_calendar
        origin_index = first_index - calendar.on(spec.origin).index
    for index, row in sessions.items():
        actual = calendar.at(index - origin_index)
        if (
            (row["mic"], row["calendar_version"], row["session_date"], row["world_id"])
            != (spec.mic, actual.calendar_version, actual.date.isoformat(), first["world_id"])
            or parse_stamp(row["open_utc"]) != actual.open_utc
            or parse_stamp(row["close_utc"]) != actual.close_utc
            or row["early_close"] is not actual.early_close
        ):
            raise ArtifactError(
                "Public relative calendar session or clock differs from the exchange"
            )
    return calendar, origin_index


def _relative_clock(row, sessions, calendar, origin_index):
    index = row["session_index"]
    session = sessions.get(index)
    if session is None or any(
        row[key] != session[key] for key in ("session_date", "mic", "calendar_version", "world_id")
    ):
        raise ArtifactError("Conflicting relative calendar or economic session")
    start_index = integer(row["window_start_index"], "relative window start", -10000)
    end_index = integer(row["window_end_index"], "relative window end", -10000)
    start = iso_date(row["window_start"])
    end = iso_date(row["session_date"])
    if (
        end_index != index
        or row["window_end"] != row["session_date"]
        or start_index >= end_index
        or start >= end
        or calendar.on(start).index + origin_index != start_index
    ):
        raise ArtifactError("Invalid relative window anchors")
    field = row["field_id"]
    if row["kind"] == "ROLLING":
        if RETURN_FIELDS.get(end_index - start_index) != field:
            raise ArtifactError("Relative window anchors do not match the return horizon")
    elif row["kind"] != "DIRECT_ENDPOINT" or field != "endpoint_price_return":
        raise ArtifactError("Unsupported available relative observation kind")
    if not (
        str(row["entity_id"]).startswith("listing:")
        and str(row["benchmark_id"]).startswith("fund:")
        and row["benchmark_basis_id"] == FUND_BASIS
    ):
        raise ArtifactError("Invalid relative source identities")
    if any(ref.rsplit("/", 1)[-1] > row["session_date"] for ref in row["source_refs"]):
        raise ArtifactError("Future relative source reference")
    for_identity = (
        (row["entity_id"], PRICE_BASIS, STOCK_DELAY),
        (row["benchmark_id"], FUND_BASIS, FUND_DELAY),
    )
    refs = {
        source_id(row["world_id"], entity, basis, day)
        for entity, basis, _ in for_identity
        for day in (row["window_start"], row["window_end"])
    }
    if len(row["source_refs"]) != len(refs) or set(row["source_refs"]) != refs:
        raise ArtifactError("Relative source references do not match the entities and anchors")
    available = parse_stamp(row["available_at"])
    close = calendar.at(index - origin_index).close_utc
    if available < max(close + delay for _, _, delay in for_identity):
        raise ArtifactError("Premature relative availability for the regular-session close")
    return available, for_identity


def _check_retained_legs(row, available, identities, observed):
    source_fields = ("close", row["field_id"]) if row["kind"] == "ROLLING" else ("close",)
    for entity, basis, _ in identities:
        for field in source_fields:
            source = observed.get((entity, field))
            if source is None:
                continue  # The independently verified session clock still applies.
            validate_row(OBS, source)
            keys = ("world_id", "mic", "calendar_version", "session_date")
            if field != "close":
                keys += ("window_start", "window_start_index", "window_end", "window_end_index")
            if (
                source["basis_id"] != basis
                or any(source[key] != row[key] for key in keys)
                or source["status"] != "AVAILABLE"
            ):
                raise ArtifactError("Retained relative source does not match the observation")
            if available < parse_stamp(source["available_at"]):
                raise ArtifactError("Relative clock precedes retained relative source availability")


def _older_close_clocks(path, index):
    """Resolve a retained direct-endpoint start outside the rolling lookback."""
    clocks = {}
    for row in json_rows(path):
        if row["session_index"] > index:
            break
        if row["session_index"] == index and row["field_id"] == "close":
            clocks[row["entity_id"]] = row["available_at"]
    return clocks


def admitted_relative_rows(root, *, sessions=None, observations=None, scoring_calendar=None):
    """Read relative rows with public-only clocks before ranking or artifact admission."""
    if sessions is None:
        sessions = {}
        _scan_table(root / SESSIONS, SESSIONS, sessions, set(), None)
    calendar, origin_index = _calendar_for_relative(sessions, scoring_calendar)
    if observations is None:
        observations = json_rows(root / OBS)
    groups = groupby(observations, key=lambda row: row["session_index"])
    pending = next(groups, None)
    last = None
    observed = {}
    close_clocks = {}
    horizon = max(RETURN_FIELDS)
    for row in json_rows(root / REL):
        validate_row(REL, row)
        if row["status"] == "AVAILABLE":
            available, identities = _relative_clock(row, sessions, calendar, origin_index)
            index = row["session_index"]
            if index != last:
                if last is not None and index < last:
                    raise ArtifactError("Out-of-order available relative session")
                close_clocks = {
                    i: clocks for i, clocks in close_clocks.items() if i >= index - horizon
                }
                observed = {}
                while pending is not None and pending[0] <= index:
                    i, sources = pending
                    if i >= index - horizon:
                        close_clocks[i] = {}
                        for source in sources:
                            key = (source["entity_id"], source["field_id"])
                            if key[1] == "close":
                                close_clocks[i][key[0]] = source["available_at"]
                            if i == index and key[1] in _RELATIVE_INPUTS:
                                if key in observed:
                                    raise ArtifactError("Ambiguous retained relative source")
                                observed[key] = source
                    pending = next(groups, None)
                last = index
            _check_retained_legs(row, available, identities, observed)
            start = row["window_start_index"]
            earlier = close_clocks.get(start, {})
            if row["kind"] == "DIRECT_ENDPOINT" and start < index - horizon and start in sessions:
                earlier = _older_close_clocks(root / OBS, start)
            for entity, _, _ in identities:
                if entity in earlier:
                    clock = earlier[entity]
                    if clock is None or parse_stamp(clock) > available:
                        raise ArtifactError(
                            "Relative clock precedes retained relative source availability"
                        )
        yield row


def _observations_and_relatives(root, sessions, entities, catalogue):
    counts = Counter()
    number = 0

    def observations():
        nonlocal number
        for row in _table_rows(root / OBS, OBS, sessions, entities, catalogue):
            counts[row["status"]] += 1
            number += 1
            yield row

    observed = observations()
    relatives = admitted_relative_rows(root, sessions=sessions, observations=observed)
    relative_summary = _scan_table(root / REL, REL, sessions, entities, catalogue, rows=relatives)
    for _ in observed:
        pass  # Check technical rows even when no available return used them.
    return {REL: relative_summary, OBS: (number, dict(counts))}


def _scan_csv(path, name, catalogue):
    if catalogue is None:
        raise ArtifactError("Compatibility catalogue is required")
    kind = "stock" if name.endswith("stocks.csv") else "etf"
    expected = catalogue.headers[kind]
    payload = path.read_bytes()
    without_crlf = payload.replace(b"\r\n", b"")
    if b"\r" in without_crlf or b"\n" in without_crlf or not payload.endswith(b"\r\n"):
        raise ArtifactError("Compatibility payload requires canonical CRLF")
    rows = csv.reader(io.StringIO(payload.decode("utf-8"), newline=""), strict=True)
    if tuple(next(rows, ())) != expected:
        raise ArtifactError("Compatibility header mismatch")
    count = 0
    withheld = [
        i
        for i, column in enumerate(catalogue.mappings[kind])
        if column["proposed_stage"] in {"INTEGRATED", "WITHHELD"}
    ]
    for row in rows:
        if len(row) != len(expected):
            raise ArtifactError("Compatibility row width mismatch")
        if any(row[i] for i in withheld):
            raise ArtifactError("Withheld compatibility field contains a value")
        for cell in row:
            safe_text(cell)
        count += 1
    return count, {}


def verify_public(directory, *, catalogue: Catalogue | None = None, scan=True, adversarial=False):
    """Verify the exact allowlisted subtree and optionally validate row schemas."""
    try:
        root = _directory(directory)
        manifest, entries = read_manifest(root, adversarial=adversarial)
        _verify_files(root, entries, ignored=MANIFEST)
        if scan:
            sessions, entities = {}, set()
            priorities = {_UNIVERSE: 0, SESSIONS: 1}
            relative_summaries = None
            for item in sorted(manifest["files"], key=lambda f: priorities.get(f["path"], 2)):
                name = item["path"]
                if name in (REL, OBS):
                    if relative_summaries is None:
                        relative_summaries = _observations_and_relatives(
                            root,
                            sessions,
                            entities,
                            catalogue,
                        )
                    count, statuses = relative_summaries[name]
                elif name.endswith(".csv"):
                    count, statuses = _scan_csv(root / name, name, catalogue)
                else:
                    count, statuses = _scan_table(root / name, name, sessions, entities, catalogue)
                if (count, statuses) != (item["records"], item["statuses"]):
                    raise ArtifactError("Public record or status counts differ")
        return manifest
    except (AttributeError, KeyError, OSError, OverflowError, TypeError, ValueError) as exc:
        raise ArtifactError(str(exc)) from exc
