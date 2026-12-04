"""Exercise C12 in actual sealed information and F0/F4-R market paths."""

import json
import math
import subprocess
import sys
from dataclasses import asdict
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from earnings_case import IDENTITY, WORLD, config, histories

from sdo.artifacts import ArtifactError
from sdo.core import EARNINGS, EARNINGS_EVENTS, generate, handoff, verify_run
from sdo.earnings.admission import admit_history
from sdo.earnings.model import METHOD, Mechanism, ResponseError, ResponsePolicy, kernel, score
from sdo.earnings.outcomes import measure_outcomes
from sdo.earnings.plan import ResponsePlan
from sdo.earnings.qualification import audit_contributions
from sdo.identity import RunIdentity
from sdo.market.engine import MarketEngine
from sdo.public_data import json_rows
from sdo.qualification import check_portfolios, check_technical
from sdo.rng import SemanticKey, SemanticStream
from sdo.scenario import Assignment, Scenario
from sdo.technical import Catalogue

SEED = 418877


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    return histories(tmp_path_factory.mktemp("sealed_information"), config())


def blocks(engine, count):
    return list(engine.blocks(count))


def combine(blocks, field):
    return np.concatenate([getattr(block, field) for block in blocks], axis=-1)


def parameters(mode):
    return ResponsePolicy(SEED, mode)


def test_fixed_full_kernel_and_qualified_domains():
    assert score(0, 0, 0, 0, 0) == 0
    assert score(-0.20, -0.02, 0, 0, 0) < 0 < score(0.20, -0.02, 0, 0, 0)
    assert score(0, 0, None, 0, 0) is None
    with pytest.raises(ResponseError):
        score(float("inf"), 0, 0, 0, 0)
    with pytest.raises(ResponseError):
        kernel(0)
    with pytest.raises(ResponseError):
        ResponsePolicy(SEED, "pead")
    kernel_in_full = kernel()
    assert len(kernel_in_full) == 60 and sum(kernel_in_full) == pytest.approx(1)
    assert kernel_in_full[10] == pytest.approx(kernel_in_full[0] / 2)
    assert sum(kernel_in_full[:5]) < 1


def test_simultaneous_release_batch_and_scenario_composition(tmp_path):
    case = config(n=2)
    target = date(2021, 1, 1)
    actual = datetime(2021, 5, 7, 13, tzinfo=UTC)
    _, history, _ = histories(
        tmp_path, case, changes={listing.issuer_id: {target: actual} for listing in case.listings}
    )
    peer = ResponsePlan(case, history, parameters(Mechanism.PEER))
    events = [event for event in peer.events if event.packet.target == target.isoformat()]
    assert len(events) == 2 and events[0].start == events[1].start
    assert all(event.status == "QUALIFIED" for event in events)
    day = events[0].start
    rows = list(peer.at(day))
    for event in events:
        (other,) = [item for item in events if item.listing != event.listing]
        (side,) = [
            row
            for row in rows
            if row.event_id == other.packet.event_id and row.listing == event.listing
        ]
        assert side.peer == pytest.approx(0.02 * other.latent_z)
    scheduled = Scenario(
        (
            Assignment(
                "probe",
                "scheduled-return",
                1,
                "market",
                "market",
                case.calendar().at(day).date.isoformat(),
                1,
                0.005,
                True,
            ),
        )
    )
    schedule_only = blocks(MarketEngine(case, scenario=scheduled), 23)
    combined = blocks(MarketEngine(case, scenario=scheduled, response=peer), 29)
    peer_only = blocks(MarketEngine(case, response=peer), 31)
    actual_delta = combine(combined, "log_returns") - combine(peer_only, "log_returns")
    scenario_delta = combine(schedule_only, "log_returns") - combine(combined, "background_returns")
    assert np.allclose(actual_delta, scenario_delta, rtol=0, atol=1e-14)


def test_unrelated_issuer_preserves_existing_own_responses(source):
    _, history, _ = source
    a, b = config(), config(n=4)
    ground = ResponsePlan(a, history, parameters(Mechanism.PEAD))
    enlarged = ResponsePlan(b, history, parameters(Mechanism.PEAD))
    first = combine(blocks(MarketEngine(a, response=ground), 13), "log_returns")
    other = combine(blocks(MarketEngine(b, response=enlarged), 15), "log_returns")
    assert np.array_equal(first, other[: len(a.listings)])


@pytest.mark.parametrize("model", ["F0", "F4-R"])
def test_disabled_and_enabled_share_exact_background_and_pre_event_prices(source, model):
    case = config(model)
    _, reuse, _ = source
    base = blocks(MarketEngine(case), 13)
    disabled = ResponsePlan(case, reuse, parameters(Mechanism.DISABLED))
    idle = blocks(MarketEngine(case, response=disabled), 27)
    assert np.array_equal(combine(base, "log_returns"), combine(idle, "log_returns"))
    impact = ResponsePlan(case, reuse, parameters(Mechanism.EFFICIENT))
    active = blocks(MarketEngine(case, response=impact), 19)
    assert np.array_equal(combine(base, "log_returns"), combine(active, "background_returns"))
    for field in ("market_factor", "sector_factors", "issuer_residuals"):
        assert np.array_equal(combine(base, field), combine(active, field))
    day = next(row.start for row in impact.events if row.status == "QUALIFIED")
    zero = {i: b for block in base for i, b in zip(block.indices, block.bars, strict=True)}
    treated = {i: b for block in active for i, b in zip(block.indices, block.bars, strict=True)}
    assert all(np.array_equal(zero[i].close, treated[i].close) for i in zero if i < day)
    assert np.array_equal(zero[day].previous_close, treated[day].previous_close)
    got = list(impact.at(day))
    expected = np.array(
        [
            math.fsum(row.overnight for row in got if row.listing == listing.entity_id)
            for listing in case.listings
        ]
    )
    assert np.allclose(treated[day].overnight - zero[day].overnight, expected, rtol=0, atol=1e-14)
    assert any(not np.array_equal(zero[i].close, treated[i].close) for i in treated if i >= day)
    for i, bar in treated.items():
        assert np.all(bar.high >= np.maximum(bar.open, bar.close))
        assert np.all(bar.low <= np.minimum(bar.open, bar.close))
        assert np.all(bar.volume >= 0)
        assert np.allclose(
            np.log(bar.close / bar.previous_close),
            bar.overnight + bar.intraday,
            rtol=1e-10,
            atol=1e-10,
        ), i


@pytest.mark.parametrize("mode", list(Mechanism)[1:])
def test_independent_attribution_and_private_mechanisms(source, mode):
    case = config()
    _, reuse, _ = source
    plan = ResponsePlan(case, reuse, parameters(mode))
    market = MarketEngine(case, response=plan)
    realized = blocks(market, 41)
    first, stop = case.initial_index + 1, case.stop_index
    receipts = tuple(plan.receipts(first, stop))
    ledger = [asdict(row) for block in realized for day in block.earnings for row in day]
    draws = {}
    for index in {row["session_index"] for row in ledger}:
        day = market.calendar.at(index).date.isoformat()
        key = SemanticKey(SEED, f"{METHOD}:{WORLD}", "risk", "market", day)
        draws[index] = float(SemanticStream(key).generator.normal(0.0008, 0.008))
    assert (
        audit_contributions(receipts, ledger, first, stop, mode=mode.value, risk_draws=draws)[
            "qualified_events"
        ]
        > 0
    )
    assert any(row["right_censored"] and row["status"] == "QUALIFIED" for row in receipts)
    assert any(event.status != "QUALIFIED" for event in plan.events)
    slots = {row.entity_id: i for i, row in enumerate(case.listings)}
    for block in realized:
        expected = block.background_returns.copy()
        for offset, day in enumerate(block.earnings):
            for row in day:
                expected[slots[row.listing], offset] += row.total
        assert np.allclose(block.log_returns, expected, rtol=1e-10, atol=1e-10)
    if mode == Mechanism.REVISION:
        assert any(row["revision"] and row["lag"] > 0 for row in ledger)
    if mode == Mechanism.PEER:
        assert any(row["peer"] for row in ledger)
        by_id = {event.packet.event_id: event for event in plan.events}
        for row in ledger:
            if row["peer"] == 0:
                continue
            event = by_id[row["event_id"]]
            eligible = [
                p
                for p in plan.events
                if p.start == event.start
                and p.status == "QUALIFIED"
                and p.listing != row["listing"]
            ]
            assert event.listing != row["listing"]
            assert row["peer"] == pytest.approx(0.02 * event.latent_z / len(eligible))
    if mode == Mechanism.VOL_VOLUME:
        assert any(row["noise"] and row["volume"] > 1 for row in ledger)
    if mode == Mechanism.ATTENTION:
        assert any(row["known_session_load"] for row in receipts)
        for row in receipts:
            assert row["fraction"] == pytest.approx(
                min(0.85, max(0.2, 0.85 - 0.012 * row["known_session_load"]))
            )


def _generated_risk_case(admitted):
    case = config()
    plan = ResponsePlan(case, admitted, parameters(Mechanism.RISK))
    engine = MarketEngine(case, response=plan)
    first, stop = engine.next_index, case.stop_index
    receipts = list(plan.receipts(first, stop))
    rows = [asdict(row) for block in engine.blocks(41) for day in block.earnings for row in day]
    draws = {}
    for index in range(first, stop):
        day = engine.calendar.at(index).date.isoformat()
        key = SemanticKey(SEED, f"{METHOD}:{WORLD}", "risk", "market", day)
        draws[index] = float(SemanticStream(key).generator.normal(0.0008, 0.008))
    return receipts, rows, first, stop, draws


@pytest.fixture(scope="module")
def risk_case(source):
    return _generated_risk_case(source[1])


def test_generated_risk_coverage_includes_only_observed_lags(risk_case):
    events, rows, first, stop, draws = risk_case
    result = audit_contributions(events, rows, first, stop, mode="risk", risk_draws=draws)
    expected = {
        (event["event_id"], lag)
        for event in events
        if event["status"] == "QUALIFIED"
        for lag in range(1, 61)
        if first <= event["index"] + lag < stop
    }
    assert len(rows) == 980 and result["qualified_events"] == 18
    assert result["checked_risk_rows"] == len(expected) == 962
    assert expected == {(row["event_id"], row["lag"]) for row in rows if row["lag"]}
    assert any(
        event["status"] == "QUALIFIED"
        and event["right_censored"]
        and 1 < event["applied_lag_stop"] < 61
        and (event["event_id"], 60) not in expected
        for event in events
    )


@pytest.mark.parametrize(
    ("mutation", "reason"),
    [
        ("all", "missing risk attribution"),
        ("single", "missing risk attribution"),
        ("duplicate", "duplicate risk attribution"),
        ("value", "realized shared risk"),
        ("listing", "incompatible risk attribution identity"),
        ("source", "incompatible risk attribution identity"),
        ("noise", "unrelated mechanism in risk attribution"),
    ],
)
def test_generated_risk_mutations_rejected(risk_case, mutation, reason):
    events, rows, first, stop, draws = risk_case
    sample = next(i for i, row in enumerate(rows) if row["risk"] != 0)
    row = rows[sample]
    if mutation == "all":
        change = [item for item in rows if item["lag"] == 0]
        assert len(rows) - len(change) == 962
    elif mutation == "single":
        change = rows[:sample] + rows[sample + 1 :]
    elif mutation == "duplicate":
        change = [*rows, row]
    else:
        overrides = {
            "value": {"risk": row["risk"] + 0.001},
            "listing": {
                "listing": next(
                    item["listing"] for item in rows if item["listing"] != row["listing"]
                )
            },
            "source": {"source_ref": "unrelated-release"},
            "noise": {"noise": 0.001},
        }
        change = [*rows[:sample], row | overrides[mutation], *rows[sample + 1 :]]
    with pytest.raises(ResponseError, match=reason):
        audit_contributions(events, change, first, stop, mode="risk", risk_draws=draws)


def test_generated_zero_score_requires_zero_risk_rows(source, monkeypatch):
    monkeypatch.setattr("sdo.earnings.plan.score", lambda *inputs: 0.0)
    events, rows, first, stop, draws = _generated_risk_case(source[1])
    assert all(row["risk"] == 0 for row in rows)
    result = audit_contributions(events, rows, first, stop, mode="risk", risk_draws=draws)
    assert result["qualified_events"] == 18 and result["checked_risk_rows"] == 962
    without_zero_rows = [row for row in rows if row["lag"] == 0]
    with pytest.raises(ResponseError, match="missing risk attribution"):
        audit_contributions(events, without_zero_rows, first, stop, mode="risk", risk_draws=draws)


def test_generated_zero_shared_draw_requires_zero_risk_row(source, risk_case, monkeypatch):
    original = next(row for row in risk_case[1] if row["risk"] != 0)
    index = original["session_index"]
    day = config().calendar().at(index).date.isoformat()
    stream = ResponsePolicy.stream

    def with_zero_draw(policy, world, component, entity, purpose):
        if component == "risk" and purpose == day:
            return SimpleNamespace(normal=lambda mean, sd: 0.0)
        return stream(policy, world, component, entity, purpose)

    monkeypatch.setattr(ResponsePolicy, "stream", with_zero_draw)
    events, rows, first, stop, draws = _generated_risk_case(source[1])
    draws[index] = 0.0
    source_row = next(
        row
        for row in rows
        if row["event_id"] == original["event_id"] and row["session_index"] == index
    )
    assert source_row["risk"] == 0.0
    assert (
        audit_contributions(events, rows, first, stop, mode="risk", risk_draws=draws)[
            "checked_risk_rows"
        ]
        == 962
    )
    with pytest.raises(ResponseError, match="missing risk attribution"):
        audit_contributions(
            events,
            [row for row in rows if row is not source_row],
            first,
            stop,
            mode="risk",
            risk_draws=draws,
        )


def test_bound_history_and_response_checkpoint_prefix(source):
    artifact, admitted, _ = source
    with pytest.raises(ArtifactError, match="different run"):
        admit_history(artifact, expected_identity=RunIdentity("a" * 64, "b" * 40, "c" * 64))
    again = admit_history(artifact, expected_identity=IDENTITY)
    assert admitted == again
    major = config()
    minor = config(sessions=110, reverse=True)
    plan = ResponsePlan(major, admitted, parameters(Mechanism.PEAD))
    other = ResponsePlan(minor, again, parameters(Mechanism.PEAD))
    assert plan.identity == other.identity
    first = MarketEngine(major, response=plan)
    one = first.advance(177)
    frozen = first.checkpoint()
    later = blocks(first, 19)
    resumed = blocks(MarketEngine.restore(major, frozen, response=plan), 37)
    with pytest.raises(ValueError, match="earnings plan mismatch"):
        MarketEngine.restore(
            major, frozen, response=ResponsePlan(major, admitted, parameters(Mechanism.RISK))
        )
    assert np.array_equal(combine(later, "log_returns"), combine(resumed, "log_returns"))
    shorter = blocks(MarketEngine(minor, response=other), 21)
    prefix = combine([one, *later], "log_returns")
    assert np.array_equal(
        prefix[:, : combine(shorter, "log_returns").shape[1]], combine(shorter, "log_returns")
    )


def test_outcome_excludes_opening_gap_and_records_censoring(source):
    _, admitted, _ = source
    case = config()
    plan = ResponsePlan(case, admitted, parameters(Mechanism.EFFICIENT))
    rows, _, _ = measure_outcomes(plan, MarketEngine(case, response=plan))
    row = next(item for item in rows if item["score_status"] == "QUALIFIED")
    assert row["day_zero_close_to_close"] != row["day_zero_open_entry"]
    assert row["windows"]["60"]["open_entry_log_return"] == pytest.approx(
        row["day_zero_open_entry"] + row["windows"]["60"]["observed_log_return"]
    )
    assert any(item["windows"]["60"]["status"] == "RIGHT_CENSORED" for item in rows)


def test_treated_artifact_and_actual_isolation(source, tmp_path):
    _, admitted, shares = source
    case = config(sessions=110)
    plan = ResponsePlan(case, admitted, parameters(Mechanism.PEAD))
    catalogue = Catalogue.load(Path("contracts"))
    baseline = generate(
        case,
        tmp_path,
        catalogue,
        shares=shares,
        revision="d" * 40,
        lock="c" * 64,
        history="observed",
    )
    treated = generate(
        case,
        tmp_path,
        catalogue,
        response=plan,
        shares=shares,
        revision="d" * 40,
        lock="c" * 64,
        history="observed",
    )
    _, manifest = verify_run(treated, catalogue)
    assert (treated / EARNINGS).is_file() and (treated / EARNINGS_EVENTS).is_file()
    assert list(json_rows(treated / EARNINGS))
    assert all(not row["path"].startswith("truth/") for row in manifest["files"])
    for path in ("native/market_bars.jsonl", "native/fund_bars.jsonl"):
        assert (baseline / "public" / path).read_bytes() != (treated / "public" / path).read_bytes()
    assert check_portfolios(treated)
    assert check_technical(treated)["independent_sma20"] > 0
    target = handoff(treated, tmp_path, catalogue)
    if sys.platform != "linux":
        print('EARNINGS_ISOLATION {"status":"BLOCKED","platform":"native-Windows"}')
        return
    code = (
        "import json,sys\nfrom pathlib import Path\nfrom sdo.isolation import restrict_to\n"
        "public,secret=map(Path,sys.argv[1:]); abi=restrict_to(public)\n"
        "assert (public/'native/market_bars.jsonl').read_bytes()\n"
        "try:\n secret.read_bytes()\n"
        "except PermissionError:\n print(json.dumps(dict(status='PASS',abi=abi,truth='DENIED')))\n"
        "else:\n raise AssertionError('Earnings truth was readable')"
    )
    result = subprocess.run(
        [sys.executable, "-c", code, str(target), str(treated / EARNINGS)],
        check=True,
        text=True,
        capture_output=True,
    )
    assert json.loads(result.stdout)["truth"] == "DENIED"
    print("EARNINGS_ISOLATION " + result.stdout.strip())
