"""Shared canonical JSON and strict scalar contracts."""

import json
import re
from datetime import date
from hashlib import sha256


def canonical_json(value):
    """Encode a native JSON value with SDO's deterministic UTF-8 convention."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).encode("utf-8")


def digest(payload):
    return sha256(payload).hexdigest()


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON field {key!r}")
        result[key] = value
    return result


def strict_json(payload):
    """Read UTF-8 JSON, refusing duplicate fields and nonstandard constants."""
    if type(payload) is not bytes:
        raise ValueError("Expected UTF-8 JSON bytes")
    try:
        return json.loads(
            payload.decode("utf-8"), object_pairs_hook=_object, parse_constant=_constant
        )
    except RecursionError as exc:
        raise ValueError("JSON nesting exceeds the decoder limit") from exc


def _constant(value):
    raise ValueError(f"Invalid JSON constant {value}")


def fields(value, required, optional=()):
    if type(value) is not dict:
        raise ValueError("Expected a JSON object")
    if required - value.keys() or value.keys() - required - set(optional):
        raise ValueError(
            f"Expected fields {sorted(required)} and optional fields {sorted(optional)}"
        )
    return value


def integer(value, name, minimum, maximum=None):
    if type(value) is not int or value < minimum or (maximum is not None and value > maximum):
        raise ValueError(f"Invalid integer {name}")
    return value


def text(value, name):
    if type(value) is not str or not value.strip():
        raise ValueError(f"Invalid string {name}")
    return value


def iso_date(value):
    if type(value) is not str or re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) is None:
        raise ValueError("Expected an ISO date in YYYY-MM-DD form")
    return date.fromisoformat(value)


def hex_digest(value):
    if type(value) is not str or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError("Expected a lowercase SHA-256 digest")
    return value
