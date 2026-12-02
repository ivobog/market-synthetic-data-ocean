import json
from copy import deepcopy
from pathlib import Path

import pytest

from sdo.config import ConfigurationError, ExperimentConfig
from sdo.identity import new_invocation_id

FIXTURES = Path(__file__).with_name("fixtures")


def load_config():
    return json.loads((FIXTURES / "foundation_config.json").read_bytes())


def test_exact_canonical_configuration():
    expected = json.loads((FIXTURES / "configuration_golden.json").read_bytes())
    config = ExperimentConfig.from_mapping(load_config())
    assert config.canonical_bytes() == expected["canonical"].encode("utf-8")
    assert config.config_sha256 == expected["sha256"]
    assert ExperimentConfig.from_json(config.canonical_bytes()) == config
    assert [e.entity_id for e in config.universe] == sorted(e.entity_id for e in config.universe)
    listing = next(e for e in config.universe if e.kind == "listing")
    assert (listing.entity_id, listing.issuer_id, listing.symbol) == (
        "listing:SYN000042:XNYS",
        "issuer:SYN000001",
        "SYN000999",
    )


def test_reordered_and_augmented_fictional_entities_keep_identity():
    raw = load_config()
    initial = ExperimentConfig.from_mapping(raw)
    raw["universe"].reverse()
    assert ExperimentConfig.from_mapping(raw).canonical_bytes() == initial.canonical_bytes()
    raw["universe"].insert(
        0,
        {
            "entity_id": "sector:OTHER",
            "kind": "sector",
            "description": "Unrelated fictional sector",
        },
    )
    extended = ExperimentConfig.from_mapping(raw)
    established = {e.entity_id: e for e in initial.universe}
    assert {e.entity_id: e for e in extended.universe if e.entity_id in established} == established
    assert extended.config_sha256 != initial.config_sha256


def test_run_identity_and_export_window_are_separate_from_stream_identity():
    raw = load_config()
    raw["horizon"] = 60
    first = ExperimentConfig.from_mapping(raw)
    raw["horizon"] = 250
    raw["export_window"] = {"start": 20, "stop": 250}
    second = ExperimentConfig.from_mapping(raw)
    provenance = {"generator_revision": "a" * 40, "dependency_lock_sha256": "b" * 64}
    first_run = first.run_identity(**provenance)
    assert first.config_sha256 != second.config_sha256
    assert first_run == first.run_identity(**provenance)
    assert first_run.run_id != second.run_identity(**provenance).run_id
    assert (
        first_run.run_id
        != first.run_identity(**(provenance | {"generator_revision": "c" * 40})).run_id
    )
    assert new_invocation_id() != new_invocation_id()
    args = ("issuer", "issuer:SYN000001", "volume")
    assert first.random_key(*args).canonical_bytes() == second.random_key(*args).canonical_bytes()


@pytest.mark.parametrize(
    ("path", "bad"),
    [
        (("schema_version",), True),
        (("schema_version",), 2),
        (("seed",), False),
        (("seed",), -1),
        (("seed",), 2**128),
        (("seed",), 1.0),
        (("horizon",), -1),
        (("horizon",), float("inf")),
        (("horizon",), float("nan")),
        (("horizon",), 10_000),
        (("horizon",), 30.0),
        (("warmup", "sessions"), True),
        (("warmup", "sessions"), 10_000),
        (("warmup", "quarters"), -1),
        (("warmup", "quarters"), 100_000),
        (("calendar", "origin"), "2023-11-23"),
        (("calendar", "origin"), "20231122"),
        (("calendar", "origin"), "2023-02-29"),
        (("calendar", "range_start"), "2034-01-01"),
        (("calendar", "version"), "v2"),
        (("calendar", "mic"), "XHKG"),
        (("model", "namespace"), ""),
        (("model", "version"), 1),
        (("export_window",), {"start": 0, "stop": 251}),
        (("stream_version",), "v2"),
    ],
)
def test_reject_invalid_config(path, bad):
    raw = load_config()
    target = raw
    for part in path[:-1]:
        target = target[part]
    target[path[-1]] = bad
    with pytest.raises(ConfigurationError):
        ExperimentConfig.from_mapping(raw)


def test_reject_missing_and_unknown_config_fields_and_untyped_json():
    raw = load_config()
    for key in ("seed", "model", "calendar", "horizon", "warmup", "universe"):
        with pytest.raises(ConfigurationError):
            ExperimentConfig.from_mapping({k: v for k, v in raw.items() if k != key})
    for invalid in (raw | {"today": "2023-11-22"}, raw | {"warmup": {"sessions": 10}}):
        with pytest.raises(ConfigurationError):
            ExperimentConfig.from_mapping(invalid)
    for invalid in (b'{"seed":42,"seed":0}', b'{"horizon":NaN}', b'{"horizon":Infinity}'):
        with pytest.raises(ConfigurationError):
            ExperimentConfig.from_json(invalid)


@pytest.mark.parametrize(
    "mutation",
    [
        {"issuer_id": "issuer:SYN777"},
        {"sector_id": "exchange:XNYS"},
        {"exchange_id": "exchange:ARCX"},
        {"currency": "EUR"},
        {"symbol": "AAPL"},
        {"entity_id": "listing:SYN000042:XNAS"},
        {"kind": "unknown"},
        {"entity_id": "listing:SYNcafé:XNYS"},
        {"exists_from": "2021-12-31"},
        {"exists_from": "2024-01-01", "exists_to": "2024-01-01"},
        {"scenario_status": "hidden"},
    ],
)
def test_reject_invalid_entity_and_reference(mutation):
    raw = load_config()
    raw["universe"][0].update(mutation)
    with pytest.raises(ConfigurationError):
        ExperimentConfig.from_mapping(raw)


def test_reject_duplicate_entity_id():
    raw = load_config()
    raw["universe"].append(deepcopy(raw["universe"][0]))
    with pytest.raises(ConfigurationError, match="Duplicate"):
        ExperimentConfig.from_mapping(raw)
