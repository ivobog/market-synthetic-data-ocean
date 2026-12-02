import json
import subprocess
import sys
from hashlib import sha256

import pytest
from test_f0_helpers import EXAMPLE, config

from sdo.artifacts import ArtifactError, verify_artifact
from sdo.market import (
    MarketEngine,
    MarketError,
    canonical_line,
    iter_native,
    publish_small_history,
    validate_bar,
)
from sdo.market.records import BARS, FACTORS, QUOTES, SESSIONS, UNIVERSE, block_records


def payload(cfg, chunk=32, warmup=True):
    return list(iter_native(cfg, include_warmup=warmup, private_factors=True, chunk_size=chunk))


def test_repeat_and_generated_30_60_250_prefix_consistency():
    short, middle, long = [payload(config(horizon=n)) for n in (30, 60, 250)]
    assert short == payload(config(horizon=30))
    for first, reference, horizon in ((short, middle, 30), (middle, long, 60)):
        assert first == [
            (table, r) for table, r in reference if r.get("session_index", -1) < horizon
        ]
        assert sum(table == BARS for table, _ in first) == 3 * horizon


def test_reordering_and_unrelated_early_sorting_entity_preserve_scientific_payload():
    initial = payload(config())

    def reverse(data):
        data["experiment"]["universe"].reverse()

    assert initial == payload(config(change=reverse))

    def augment(data):
        universe = data["experiment"]["universe"]
        issuer = next(e for e in universe if e["kind"] == "issuer")
        listing = next(e for e in universe if e["kind"] == "listing")
        universe.extend(
            [
                {"entity_id": "sector:AAA", "kind": "sector", "description": "Unrelated fictional"},
                issuer | {"entity_id": "issuer:SYN000000"},
                listing
                | {
                    "entity_id": "listing:SYN000000:XNYS",
                    "issuer_id": "issuer:SYN000000",
                    "sector_id": "sector:AAA",
                    "symbol": "SYN000000",
                },
            ]
        )

    extended = payload(config(change=augment))
    kept = [
        (table, row)
        for table, row in extended
        if row.get("entity_id") != "sector:AAA"
        and not any(
            "SYN000000" in row.get(field, "") for field in ("entity_id", "issuer_id", "listing_id")
        )
    ]
    assert initial == kept


def test_export_window_and_chunking_do_not_consume_randomness():
    cfg = config()
    full = payload(cfg)
    assert full == payload(cfg, chunk=1) == payload(cfg, chunk=7)

    def window(data):
        data["experiment"]["export_window"] = {"start": 4, "stop": 9}

    partial = payload(config(change=window), 2, False)
    selected = {BARS, FACTORS}
    assert [(table, row) for table, row in partial if table in selected] == [
        (table, row) for table, row in full if table in selected and 4 <= row["session_index"] < 9
    ]
    assert [row["session_index"] for table, row in partial if table == SESSIONS] == list(
        range(3, 9)
    )
    engine = MarketEngine(cfg)
    step = engine.advance(2)
    sealed = engine.checkpoint()
    list(block_records(engine, step, True, True))
    assert engine.checkpoint() == sealed


@pytest.mark.parametrize(
    ("warmup", "first_quote", "first_bar", "total_bars"),
    [
        (0, 0, 1, 3),
        (1, -1, 0, 6),
        (3, -3, -2, 12),
    ],
)
def test_initial_quote_and_warmup_index_roles(warmup, first_quote, first_bar, total_bars):
    data = payload(config(horizon=2, warmup=warmup))
    quotes = [row for table, row in data if table == QUOTES]
    bars = [row for table, row in data if table == BARS]
    assert len(quotes) == 3 and {row["session_index"] for row in quotes} == {first_quote}
    assert all("volume" not in row and "open" not in row for row in quotes)
    assert bars[0]["session_index"] == first_bar and len(bars) == total_bars
    none = payload(config(horizon=0, warmup=0))
    assert {table for table, row in none} == {UNIVERSE}


@pytest.mark.parametrize(
    "f0", [{"initial_uniform": True}, {"initial_close": 1e-200}], ids=["uniform", "tiny"]
)
def test_checkpoint_continuation_reproduces_the_real_market_and_compiled_records(f0):
    cfg = config(warmup=4, f0=f0)
    running = MarketEngine(cfg)
    running.advance(7)
    checkpoint = running.checkpoint()
    resumed = MarketEngine.restore(cfg, checkpoint)
    assert resumed.next_index == running.next_index
    assert resumed.checkpoint() == checkpoint

    def remainder(engine, chunk):
        return [
            canonical_line(row)
            for block in engine.blocks(chunk)
            for table, row in block_records(engine, block, True, True)
        ]

    assert remainder(resumed, 1) == remainder(running, 5)
    with pytest.raises(MarketError, match="configuration mismatch"):
        MarketEngine.restore(config(horizon=20, warmup=4, f0=f0), checkpoint)


def test_checkpoint_separate_process(tmp_path):
    cfg = config()
    engine = MarketEngine(cfg)
    engine.advance(4)
    checkpoint = tmp_path / "checkpoint.json"
    checkpoint.write_bytes(engine.checkpoint())
    script = """
from pathlib import Path
import sys
from hashlib import sha256
from sdo.market import MarketConfig, MarketEngine, canonical_line
from sdo.market.records import block_records
conf = MarketConfig.from_json(Path(sys.argv[1]).read_bytes())
engine = MarketEngine.restore(conf, Path(sys.argv[2]).read_bytes())
digest = sha256()
for block in engine.blocks(1):
    for name, row in block_records(engine, block, False, True):
        digest.update(canonical_line(row))
print(digest.hexdigest())
"""
    result = subprocess.check_output(
        [sys.executable, "-c", script, str(EXAMPLE), str(checkpoint)], cwd=tmp_path, text=True
    ).strip()
    expected = sha256()
    for block in engine.blocks(4):
        for table, row in block_records(engine, block, False, True):
            expected.update(canonical_line(row))
    assert result == expected.hexdigest()


def _seal_checkpoint(data):
    def encode(obj):
        return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()

    return encode(data | {"integrity_sha256": sha256(encode(data)).hexdigest()})


def test_checkpoint_rejects_corrupt_price_and_stream_shape():
    engine = MarketEngine(config())
    engine.advance(2)
    raw = json.loads(engine.checkpoint())
    raw.pop("integrity_sha256")
    for mutation in ({"next_index": True}, {"close": [-5.0] * 3}, {"streams": {}}):
        with pytest.raises(MarketError):
            MarketEngine.restore(engine.config, _seal_checkpoint(raw | mutation))


def test_checkpoint_rejects_resealed_tiny_close_disagreement_after_a_transition():
    cfg = config(f0={"initial_close": 1e-200})
    engine = MarketEngine(cfg)
    engine.advance(1)
    checkpoint = engine.checkpoint()
    assert MarketEngine.restore(cfg, checkpoint).checkpoint() == checkpoint
    payload = json.loads(checkpoint)
    payload.pop("integrity_sha256")
    payload["close"][0] = 1e-100

    with pytest.raises(MarketError, match="checkpoint price state does not reconcile"):
        MarketEngine.restore(cfg, _seal_checkpoint(payload))


@pytest.mark.parametrize(
    "mutant",
    [
        {"open": -1.0},
        {"high": 0.1},
        {"low": 300.0},
        {"volume": 1.5},
        {"volume": True},
        {"volume": 2**63},
        {"close": float("nan")},
        {"mic": "XNAS"},
        {"currency": "EUR"},
        {"basis_id": "other"},
        {"available_at": "2023-11-22T14:30:00Z"},
        {"previous_session_date": "2023-11-22"},
        {"session_index": False},
        {"secret_factor": 0.2},
        {"status": "MISSING"},
    ],
)
def test_invalid_generated_record_rejected(mutant):
    cfg = config(horizon=1)
    engine = MarketEngine(cfg)
    row = next(row for table, row in payload(cfg) if table == BARS)
    validate_bar(row, engine, 0, row["listing_id"])
    with pytest.raises(MarketError):
        validate_bar(row | mutant, engine, 0, row["listing_id"])


def test_native_publication_referential_integrity_and_private_separation(tmp_path):
    cfg = config(horizon=3)
    identity = cfg.run_identity(generator_revision="a" * 40, dependency_lock_sha256="b" * 64)
    path = publish_small_history(cfg, tmp_path, identity, private_factors=True)
    receipt = verify_artifact(path, expected_identity=identity)
    assert FACTORS in {row.path for row in receipt.files}
    sessions = {
        json.loads(line)["session_date"] for line in (path / SESSIONS).read_bytes().splitlines()
    }
    data = (path / BARS).read_bytes()
    assert b"\r" not in data and b"seed" not in data and b"issuer_residual" not in data
    bars = [json.loads(row) for row in data.splitlines()]
    assert len(bars) == 9
    for row in bars:
        assert row["session_date"] in sessions and row["previous_session_date"] in sessions
    assert data == b"".join(canonical_line(row) for row in bars)
    with pytest.raises(ArtifactError):
        publish_small_history(cfg, tmp_path, identity)
    with pytest.raises(MarketError, match="budget"):
        publish_small_history(cfg, tmp_path, identity, max_records=1)
