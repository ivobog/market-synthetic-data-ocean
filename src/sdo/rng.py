"""Semantic PCG64 stream creation, continuation and generator-state checkpoints."""

import platform
import struct
import sys
from dataclasses import dataclass

import numpy as np

from ._contracts import canonical_json, digest, fields, hex_digest, integer, strict_json

STREAM_VERSION = "sdo-rng-v1"
MAX_SEED = 2**128 - 1
_ALGORITHM = "PCG64"
_STATE_FORMAT = "numpy-pcg64-state-v1"


class RandomStreamError(ValueError):
    """A semantic key or checkpoint cannot be used."""


def runtime_provenance():
    return {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "numpy": np.__version__,
        "system": platform.system(),
        "machine": platform.machine(),
        "byteorder": sys.byteorder,
    }


@dataclass(frozen=True, slots=True)
class SemanticKey:
    seed: int
    model_namespace: str
    component: str
    entity_id: str
    stream_purpose: str

    def __post_init__(self):
        try:
            integer(self.seed, "seed", 0, MAX_SEED)
            if any(type(item) is not str for item in self._parts()[2:]):
                raise ValueError("Semantic key fields must be strings")
        except ValueError as exc:
            raise RandomStreamError(str(exc)) from exc

    def _parts(self):
        return [
            STREAM_VERSION,
            self.seed,
            self.model_namespace,
            self.component,
            self.entity_id,
            self.stream_purpose,
        ]

    def canonical_bytes(self):
        return canonical_json(self._parts())

    @property
    def key_sha256(self):
        return digest(self.canonical_bytes())

    @property
    def entropy_words(self):
        return struct.unpack("<8I", bytes.fromhex(self.key_sha256))


def _validate_state(value):
    state = fields(value, {"bit_generator", "state", "has_uint32", "uinteger"})
    if state["bit_generator"] != _ALGORITHM:
        raise ValueError("Checkpoint must contain PCG64 state")
    core = fields(state["state"], {"state", "inc"})
    integer(core["state"], "state", 0, MAX_SEED)
    if integer(core["inc"], "inc", 1, MAX_SEED) % 2 != 1:
        raise ValueError("PCG64 increment must be odd")
    integer(state["has_uint32"], "has_uint32", 0, 1)
    integer(state["uinteger"], "uinteger", 0, 2**32 - 1)
    return state


class SemanticStream:
    """Own one mutable Generator. Construct once per key or restore to continue.

    The caller owns the draw schedule. Stream creation restarts the sequence;
    repeated observations must draw from this object's existing generator.
    Schedules must fix transformations, parameters and draws per logical step.
    """

    __slots__ = ("_generator", "_key")

    def __init__(self, key: SemanticKey):
        if not isinstance(key, SemanticKey):
            raise RandomStreamError("Stream requires a validated semantic key")
        self._key = key
        self._generator = np.random.Generator(
            np.random.PCG64(np.random.SeedSequence(key.entropy_words))
        )

    @property
    def generator(self):
        return self._generator

    def checkpoint(self, *, cursor=None):
        """Serialize actual PCG64 state and an optional caller-owned next position."""
        if cursor is not None:
            try:
                integer(cursor, "cursor", 0)
            except ValueError as exc:
                raise RandomStreamError(str(exc)) from exc
        payload = {
            "schema_version": 1,
            "algorithm": _ALGORITHM,
            "stream_version": STREAM_VERSION,
            "state_format": _STATE_FORMAT,
            "key_sha256": self._key.key_sha256,
            "environment": runtime_provenance(),
            "cursor": cursor,
            "state": self.generator.bit_generator.state,
        }
        return canonical_json({**payload, "integrity_sha256": digest(canonical_json(payload))})

    @classmethod
    def restore(cls, key: SemanticKey, checkpoint: bytes, *, expected_cursor=None):
        """Restore a same-environment checkpoint and return the stream and its cursor."""
        try:
            if type(checkpoint) is not bytes or len(checkpoint) > 16384:
                raise ValueError("Expected a bounded UTF-8 checkpoint")
            data = fields(
                strict_json(checkpoint),
                {
                    "schema_version",
                    "algorithm",
                    "stream_version",
                    "state_format",
                    "key_sha256",
                    "environment",
                    "cursor",
                    "state",
                    "integrity_sha256",
                },
            )
            claimed = hex_digest(data.pop("integrity_sha256"))
            if claimed != digest(canonical_json(data)):
                raise ValueError("Checkpoint integrity digest mismatch")
            integer(data["schema_version"], "schema_version", 1, 1)
            if (data["algorithm"], data["stream_version"], data["state_format"]) != (
                _ALGORITHM,
                STREAM_VERSION,
                _STATE_FORMAT,
            ):
                raise ValueError("Unsupported checkpoint convention")
            if not isinstance(key, SemanticKey) or hex_digest(data["key_sha256"]) != key.key_sha256:
                raise ValueError("Checkpoint semantic key mismatch")
            if data["environment"] != runtime_provenance():
                raise ValueError("Checkpoint environment differs from the running environment")
            cursor = data["cursor"]
            if cursor is not None:
                integer(cursor, "cursor", 0)
            if expected_cursor is not None and cursor != integer(expected_cursor, "cursor", 0):
                raise ValueError("Checkpoint cursor mismatch")
            state = _validate_state(data["state"])
            stream = cls(key)
            bit_generator = stream.generator.bit_generator
            expected_increment = bit_generator.state["state"]["inc"]
            if state["state"]["inc"] != expected_increment:
                raise ValueError("Checkpoint increment does not match the semantic key")
            bit_generator.state = state
            return stream, cursor
        except (TypeError, ValueError, OverflowError) as exc:
            raise RandomStreamError(str(exc)) from exc
