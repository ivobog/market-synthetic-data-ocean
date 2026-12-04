"""Independent feature, source and restricted worker checks for SDO-06B."""

import math
import os
from time import perf_counter
from types import SimpleNamespace

import pytest
from compatibility_case import LOCK, REVISION, ROOT, generate_fixture
from technical_case import request

from sdo._contracts import canonical_json, digest, strict_json
from sdo.artifacts import ArtifactError, publish_artifact
from sdo.compatibility.research import PROJECTION, open_research
from sdo.core import CONTEXT, generate
from sdo.earnings.model import Mechanism
from sdo.identity import RunIdentity
from sdo.isolation import IsolationUnavailable
from sdo.lab.methods import describe, score
from sdo.lab.outcomes import Outcomes, evaluate_world
from sdo.lab.studies import LAGS, earnings_features, relative_features
from sdo.lab.study_admission import (
    _file_digest,
    _market_prices,
    information_source,
    market_source,
    prepare_earnings,
    prepare_relative,
)
from sdo.market.spec import PRICE_BASIS, MarketConfig
from sdo.predictions import _worker
from sdo.technical import Catalogue


def test_feature_values_from_independent_closed_forms():
    panel = [
        "fund:XLK",
        "fund:SPY",
        [
            [
                100 * math.exp(-0.002 * lag),
                80 * math.exp(-0.001 * lag),
                200 * math.exp(-0.003 * lag),
            ]
            for lag in LAGS
        ],
    ]
    got = relative_features(panel)
    assert got["a-sector"] == pytest.approx(0.042)
    assert got["a-spy"] == pytest.approx(-0.042)
    assert got["a-absolute"] == pytest.approx(0, abs=1e-15)
    assert got["a-acceleration"] == pytest.approx(0, abs=1e-15)
    assert got["a-persistence"] == 0.5
    assert got["a-close30"] == pytest.approx(math.expm1(0.002 * 29))
    got = earnings_features([0.1, 0, None, ([0, 0.5, 1], 0.25, "2024-01-01"), None, []])
    assert got["b-eps"] == math.tanh(0.4)
    assert got["b-eps-revenue"] == pytest.approx(0.5 * math.tanh(0.4))
    assert got["b-r6"] == pytest.approx(0.45 * math.tanh(0.4) + 0.30 * math.tanh(1))


@pytest.mark.parametrize(
    "mutation,error",
    [
        ({"basis_id": "wrong"}, "price basis"),
        ({"available_at": "2024-01-03T14:00:00Z"}, "availability"),
        ({"world_id": "world:OTHER"}, "price identity"),
        ({"status": "MISSING"}, "price missingness"),
    ],
)
def test_resealed_native_price_challenges(tmp_path, mutation, error):
    from datetime import UTC, datetime

    day = datetime(2024, 1, 2, 21, tzinfo=UTC)
    sess = SimpleNamespace(close_utc=day, date=day.date(), mic="XNYS")
    source = SimpleNamespace(root=tmp_path, config=SimpleNamespace(world_id="world:FIXTURE"))
    row = {
        "session_index": 0,
        "listing_id": "listing:SYN000001:XNYS",
        "world_id": "world:FIXTURE",
        "basis_id": PRICE_BASIS,
        "mic": "XNYS",
        "session_date": "2024-01-02",
        "currency": "USD",
        "status": "AVAILABLE",
        "available_at": "2024-01-02T21:00:00Z",
        "close": 101.0,
    } | mutation
    raw = canonical_json(row) + b"\n"
    (tmp_path / "public").mkdir()
    (tmp_path / "public" / "prices.jsonl").write_bytes(raw)
    with pytest.raises(ArtifactError, match=error):
        _market_prices(
            source,
            {0: sess},
            {"path": "prices.jsonl", "sha256": digest(raw)},
            {"listing:SYN000001:XNYS"},
        )


@pytest.fixture(scope="module")
def native_market(tmp_path_factory):
    root = tmp_path_factory.mktemp("development-market")
    raw = request(n=11, sessions=72, warmup=1)
    raw["experiment"]["calendar"]["origin"] = "2023-11-22"
    config = MarketConfig.from_json(canonical_json(raw))
    market = generate(
        config,
        root,
        Catalogue.load(ROOT / "contracts"),
        revision=REVISION,
        lock=LOCK,
        history="observed",
    )
    envelope = _file_digest(market / "run_manifest.json")
    source = market_source(market, envelope)
    destination = root / "projections"
    destination.mkdir()
    return source, prepare_relative(source, destination, [68, 69], REVISION, LOCK)


def test_development_isolation_and_wrong_source(native_market, tmp_path):
    native, [(root, receipt), (later, _)] = native_market
    with pytest.raises(ArtifactError, match="Wrong native market source"):
        market_source(native.root, "0" * 64)
    admitted = open_research(root, receipt, revision=REVISION, lock=LOCK, cutoff=receipt.cutoff)
    request = {"id": "a-combined", "parameters": {}}
    opaque = "1" * 32
    expected = score(admitted, describe(request), opaque)
    assert len(expected) == 11
    payload = strict_json((root / PROJECTION).read_bytes())
    payload["source_view_sha256"] = "d" * 64
    raw = canonical_json(payload)
    resealed = publish_artifact(
        tmp_path, RunIdentity(digest(raw), REVISION, LOCK), {PROJECTION: raw}
    )
    with pytest.raises(ArtifactError, match="trusted admission"):
        open_research(resealed, receipt, revision=REVISION, lock=LOCK, cutoff=receipt.cutoff)
    args = (opaque, canonical_json(request).decode(), receipt.projection_sha256)
    if os.name == "nt":
        with pytest.raises(IsolationUnavailable):
            _worker("laboratory", root, *args)
        print("SDO06B_ISOLATION BLOCKED native Windows")
        return
    started = perf_counter()
    result = _worker("laboratory", root, *args)
    worker_wall = perf_counter() - started
    assert result["rows"] == expected
    with pytest.raises(ArtifactError, match="trusted admission"):
        _worker("laboratory", resealed, *args)
    paths = [
        root / PROJECTION,
        later / PROJECTION,
        native.root / CONTEXT,
        native.root / "public/native/market_bars.jsonl",
        root / ".." / later.name / PROJECTION,
    ]
    probe = _worker("probe", root, payload=canonical_json([["read", str(p)] for p in paths]))
    assert probe["results"] == ["ALLOWED"] + ["DENIED"] * 4
    print(
        "SDO06B_ISOLATION "
        + canonical_json(
            probe
            | {
                "restricted_method_and_read_s": result["worker_execution_s"],
                "restricted_startup_and_transport_s": worker_wall - result["worker_execution_s"],
                "scored_rows": len(expected),
            }
        ).decode()
    )


def test_published_earnings_is_causal(tmp_path):
    native = []
    root = tmp_path / "data"
    generate_fixture(
        root,
        mechanism=Mechanism.EFFICIENT,
        observe=lambda books, engine, path, config, cutoff: native.append(path),
    )
    source = market_source(native[0], _file_digest(native[0] / "run_manifest.json"))
    info_root = next((root / "information-source").glob("*/run_manifest.json")).parent
    interval = source.manifest["session_range"]
    info = information_source(
        info_root,
        _file_digest(info_root / "run_manifest.json"),
        (interval["start"], interval["end"]),
    )
    destination = tmp_path / "projections"
    destination.mkdir()
    result, coverage = prepare_earnings(source, info, destination, [0, 1, 2], REVISION, LOCK)
    assert any(row["status_counts"].get("EPS_AVAILABLE", 0) for row in coverage)
    for root, receipt in result:
        view = open_research(root, receipt, revision=REVISION, lock=LOCK, cutoff=receipt.cutoff)
        for _, clock, rows in view.inputs("b-eps"):
            if root == result[0][0]:
                assert dict(rows)["listing:SYN000001:XNYS"][1] == "MISSING"
            for _, cell in rows:
                if cell[1] == "AVAILABLE":
                    assert cell[0][5][1] <= cell[5] <= clock
                    if cell[0][4]:
                        assert cell[0][5][1] < cell[0][4][2] <= clock
    if os.name != "nt":
        method = {"id": "b-r6-revision", "parameters": {}}
        root, receipt = result[1]
        view = open_research(root, receipt, revision=REVISION, lock=LOCK, cutoff=receipt.cutoff)
        token = "2" * 32
        rows = score(view, describe(method), token)
        assert rows
        verdict = _worker(
            "laboratory", root, token, canonical_json(method).decode(), receipt.projection_sha256
        )
        assert verdict["rows"] == rows
        print("SDO06B_EARNINGS_ISOLATION " + canonical_json({"scored_rows": len(rows)}).decode())


def test_executable_positive_classification_is_independent_from_event():
    sessions = {
        0: ("2024-01-02", "2024-01-02T14:30:00Z", "2024-01-02T21:00:00Z"),
        1: ("2024-01-03", "2024-01-03T14:30:00Z", "2024-01-03T21:00:00Z"),
        2: ("2024-01-04", "2024-01-04T14:30:00Z", "2024-01-04T21:00:00Z"),
    }
    bars = {
        ("A", 0): (99, 100),
        ("A", 1): (120, 110),
        ("A", 2): (110, 115),
        ("B", 1): (100, 105),
        ("B", 2): (105, 106),
    }
    outcome = Outcomes(sessions, bars, (("pos", "A", 1),))
    cutoff = "2024-01-02T21:30:00Z"
    metrics = evaluate_world(
        outcome,
        {cutoff: ["A", "B"]},
        {
            cutoff: [
                {"listing_id": "A", "alert_time": cutoff},
                {"listing_id": "B", "alert_time": cutoff},
            ]
        },
        {
            "early": 0,
            "late": 0,
            "top_k": 1,
            "forward": 2,
            "extra_forwards": [1],
            "forward_thresholds": [{"sessions": 2, "threshold": 0}],
        },
    )
    assert metrics["precision"] == 1
    executable = metrics["executable_opportunities"][0]
    assert executable["precision"] == 0 and executable["recall"] == 0
    assert executable["eligible_positive"] == 1 and executable["false_alerts"] == 1
    assert metrics["details"][0]["activation_open_gap_log_return"] == pytest.approx(math.log(1.2))
    assert metrics["details"][0]["entry_log_return"] == pytest.approx(math.log(115 / 120))
