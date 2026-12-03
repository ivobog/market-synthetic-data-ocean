import csv
import io
import math
from datetime import timedelta, timezone
from hashlib import sha256
from pathlib import Path

import numpy as np
import pytest
from technical_case import KNOWN, config, shares

from sdo.market import MarketEngine, canonical_line, iter_native
from sdo.market.records import BARS, QUOTES, SESSIONS, block_records, opening_records
from sdo.technical import (
    Catalogue,
    ObservationCompiler,
    ObservationError,
    ShareCount,
    compare_returns,
    compile_history,
    endpoint_return,
    export_snapshot,
    relative_rows,
    rolling_change,
)
from sdo.technical.indicators import FIELDS, IndicatorState
from sdo.technical.inputs import parse_stamp, stamp
from sdo.technical.portfolios import portfolio_step, validate_weights

CONTRACTS = Path(__file__).resolve().parents[1] / "contracts"


def snapshots(case, *, records=None, window=None):
    return compile_history(
        case.world_id,
        case.experiment.universe,
        case.calendar(),
        case.initial_index,
        iter_native(case, include_warmup=True) if records is None else records,
        shares=shares(case),
        window=window,
    )


def raw_records(case):
    engine = MarketEngine(case)
    return engine, [row for table, row in opening_records(engine, True) if table == QUOTES]


def bars(engine, index):
    return [
        row
        for table, row in block_records(engine, engine.advance(1), True)
        if table == BARS and row["session_index"] == index
    ]


def set_price(row, close):
    row.update(close=close, open=close, high=close, low=close)


def test_independent_two_security_portfolio_compounds_and_reconciles():
    ohlc = [[9, 13, 8, 12], [22, 24, 16, 18]]
    result, simple, aum = portfolio_step(100, [10, 20], ohlc, [0.5, 0.5])
    np.testing.assert_allclose(result, [100, 125, 80, 105], rtol=1e-14)
    assert simple == pytest.approx(0.05)
    assert aum == pytest.approx(105_000_000)
    result, simple, aum = portfolio_step(
        result[3], [12, 18], [[12, 12, 12, 12], [18, 36, 18, 36]], [0.5, 0.5]
    )
    np.testing.assert_allclose(result, [105, 157.5, 105, 157.5], rtol=1e-14)
    assert simple == pytest.approx(0.5) and aum == pytest.approx(157_500_000)
    for weights in ([0.4, 0.5], [-0.1, 1.1], [np.nan, 0.5], []):
        with pytest.raises(ObservationError):
            validate_weights(weights)
    with pytest.raises(ObservationError):
        portfolio_step(100, [10, 0], ohlc, [0.5, 0.5])


def test_membership_at_open_ties_next_day_and_portfolio_gap():
    case = config(3, 3)
    engine, quotes = raw_records(case)
    assumptions = {row.entity_id: ShareCount(1000, KNOWN, "fixture:equal") for row in case.listings}
    compiler = ObservationCompiler(
        case.world_id, case.experiment.universe, engine.calendar, -1, quotes, shares=assumptions
    )
    assert all("open" not in row for row in compiler.opening_funds())
    today = bars(engine, 0)
    for row, p in zip(today, [180, 90, 160], strict=True):
        set_price(row, p)
    snap = compiler.advance(0, today)
    assert [x["listing_id"] for x in snap.memberships if x["portfolio_id"] == "fund:IWM"] == [
        case.listings[0].entity_id
    ]
    broad = next(x for x in snap.fund_rows if x["fund_id"] == "fund:SPY")
    assert broad["nav"] == pytest.approx((180 + 90 + 160) / 3)
    assert broad["flow"] == 0 and broad["flow_status"] == "AVAILABLE"
    assert broad["volume"] is None and broad["volume_status"] == "NOT_APPLICABLE"
    assert broad["range_kind"] == "weighted_constituent_extrema_bounds"
    assert all(x["known_at"] == stamp(snap.session.open_utc) for x in snap.memberships)
    second = compiler.advance(1, bars(engine, 1))
    assert [x["listing_id"] for x in second.memberships if x["portfolio_id"] == "fund:IWM"] == [
        case.listings[1].entity_id
    ]
    assert next(x for x in snap.fund_rows if x["fund_id"] == "fund:XLV")["reason_code"] == (
        "NO_ELIGIBLE_CONSTITUENT"
    )
    third = compiler.advance(2, bars(engine, 2)[1:])
    assert next(x for x in third.fund_rows if x["fund_id"] == "fund:SPY")["reason_code"] == (
        "CONSTITUENT_BAR_UNAVAILABLE"
    )
    assert third.observation(1, "close")["status"] == "AVAILABLE"


def test_future_shares_basis_currency_and_identity_are_unqualified():
    case = config(2, 1)
    engine, quotes = raw_records(case)
    cash = {
        row.entity_id: ShareCount(1000, engine.calendar.at(0).open_utc, "fixture:future")
        for row in case.listings
    }
    compiler = ObservationCompiler(
        case.world_id, case.experiment.universe, engine.calendar, -1, quotes, shares=cash
    )
    prices = bars(engine, 0)
    snapshot = compiler.advance(0, prices)
    reasons = {row["fund_id"]: row["reason_code"] for row in snapshot.fund_rows}
    assert reasons["fund:IWM"] == "SHARE_COUNT_UNAVAILABLE_AT_OPEN"
    assert reasons["fund:SPY"] is None
    compiler = ObservationCompiler(
        case.world_id, case.experiment.universe, engine.calendar, -1, quotes, shares=shares(case)
    )
    for change in (
        {"world_id": "world:SYNELSE"},
        {"listing_id": "listing:SYNUNKNOWN:XNYS"},
        {"market_regime": 0},
    ):
        with pytest.raises(ObservationError):
            compiler.advance(0, [prices[0] | change])
    broken = compiler.advance(
        0, [prices[0] | {"currency": "EUR"}, prices[1] | {"basis_id": "total-return"}]
    )
    assert [broken.observation(i, "close")["status"] for i in (0, 1)] == ["INVALID", "INVALID"]
    assert next(r for r in broken.fund_rows if r["fund_id"] == "fund:SPY")["close"] is None


@pytest.mark.parametrize(("trend", "expected"), [(0, 50), (1, 100), (-1, 0)])
def test_hand_wilder_flat_monotone_and_zero_domain(trend, expected):
    calc = IndicatorState(1)
    for i in range(28):
        c = 100 + trend * i
        last = calc.advance(np.array([[c, c, c, c, 0.0]]))
    assert last["rsi"][0] == expected
    assert last["atr"][0] == abs(trend)
    assert last["adx"][0] == (0 if trend == 0 else 100)
    assert last["plus"][0] == (100 if trend == 1 else 0)
    assert last["minus"][0] == (100 if trend == -1 else 0)
    assert math.isnan(last["tech_rvol"][0])


def test_equal_direction_moves_and_prior_channel():
    calc = IndicatorState(1)
    for i in range(21):
        last = calc.advance(np.array([[100, 102 + i, 98 - i, 100, 2.0]]))
    assert (last["plus"][0], last["minus"][0], last["dmi_balance"][0]) == (0, 0, 0)
    last = calc.advance(np.array([[120, 132, 119, 131, 4.0]]))
    assert last["range_high"][0] == 132
    assert last["prior_breakout_high"][0] == 1
    assert last["tech_rvol"][0] == 2


def test_all_first_valid_indices_masks_and_gap_reset():
    found = {}
    case = config(2, 285)
    engine, quotes = raw_records(case)
    compiler = ObservationCompiler(
        case.world_id, case.experiment.universe, engine.calendar, -1, quotes, shares=shares(case)
    )
    for index in range(285):
        prices = bars(engine, index)
        if index == 254:
            prices = prices[1:]
        snapshot = compiler.advance(index, prices, portfolio_records=False)
        for i in (0, len(case.listings) + 1):
            for row in (snapshot.observation(i, name) for name in FIELDS):
                key = (i, row["field_id"])
                if row["status"] == "AVAILABLE" and key not in found:
                    found[key] = index
                if row["status"] != "AVAILABLE":
                    assert row["value"] is None
        if index == 253:
            assert snapshot.observation(0, "adx")["status"] == "AVAILABLE"
        if index in (254, 255, 268):
            assert snapshot.observation(0, "rsi")["status"] == "MISSING"
        if index == 269:
            assert snapshot.observation(0, "rsi")["status"] == "AVAILABLE"
            assert snapshot.observation(0, "atr")["window_start_index"] == 255
        if index == 282:
            assert snapshot.observation(0, "adx")["status"] == "AVAILABLE"
    independent = {
        "close": 0,
        "tech_day_return": 1,
        "stock_r1w": 5,
        "stock_r1m": 21,
        "stock_r3m": 63,
        "stock_r1y": 252,
        "sma20": 19,
        "sma50": 49,
        "sma200": 199,
        "momentum10d": 10,
        "range_high": 19,
        "range_low": 19,
        "upper": 19,
        "lower": 19,
        "basis": 19,
        "rolling_high_1m": 20,
        "rolling_low_1m": 20,
        "rolling_high_52w": 251,
        "rolling_low_52w": 251,
        "tech_rvol": 20,
        "traded_value_30d": 29,
        "rsi": 14,
        "atr": 14,
        "atrp": 14,
        "plus": 14,
        "minus": 14,
        "adx": 27,
        "dmi_balance": 14,
        "prior_breakout_high": 20,
        "prior_breakout_low": 20,
        "sma50_atr_distance": 49,
    }
    assert {k: v for (i, k), v in found.items() if i == 0} == independent
    fund_index = next(i for i, e in enumerate(snapshot.entities) if e.entity_id == "fund:SPY")
    assert snapshot.observation(fund_index, "tech_rvol")["status"] == "NOT_APPLICABLE"
    assert found[(len(case.listings) + 1, "etf_volatility")] == 20


def test_portfolio_and_stock_clocks_at_thanksgiving_early_close():
    case = config(2, 5)
    by_index = {row.session.index: row for row in snapshots(case)}
    snap = by_index[1]  # 2023-11-24 follows the holiday and closes at 18:00 UTC
    assert snap.session.early_close and snap.session.date.isoformat() == "2023-11-24"
    i = next(n for n, e in enumerate(snap.entities) if e.entity_id == "fund:SPY")
    assert snap.observation(0, "close")["available_at"] == "2023-11-24T18:20:00Z"
    assert snap.observation(i, "close")["available_at"] == "2023-11-24T18:25:00Z"
    assert stamp(snap.evaluation_at) == "2023-11-24T18:30:00Z"
    assert (
        snap.observation(i, "close", cutoff=snap.session.close_utc + timedelta(minutes=24))["value"]
        is None
    )
    assert by_index[0].session.date.isoformat() == "2023-11-22"


def test_available_relative_returns_endpoint_and_rolling_change():
    case = config(3, 28)
    stream = list(snapshots(case, window=(24, 28)))
    current = stream[-1]
    f = next(i for i, e in enumerate(current.entities) if e.entity_id == "fund:SPY")
    a, b = current.observation(0, "stock_r1m"), current.observation(f, "stock_r1m")
    for ra, rb in ((-0.15, 0.20), (0.18, -0.1), (0.24, 0.24)):
        pair = compare_returns(a | {"value": ra}, b | {"value": rb})
        assert pair["qualification"] == "QUALIFIED"
        assert pair["relative_return"] == pytest.approx((1 + ra) / (1 + rb) - 1)
    for change in (
        {"window_start_index": 0},
        {"basis_id": "different"},
        {"value": -1},
        {"currency": "EUR"},
        {"return_basis": "total-return"},
    ):
        assert compare_returns(a, b | change)["status"] == "INVALID"
    assert compare_returns(a, b | {"value": None, "status": "MISSING"})["relative_return"] is None
    first = stream[-2]
    close = current.observation(0, "close")
    for snapshot, kind in (
        (first, "ADJACENT_EXCHANGE_SESSIONS"),
        (stream[0], "ENDPOINT_INTERVAL"),
    ):
        prior_close = snapshot.observation(0, "close")
        endpoint = endpoint_return(prior_close, close, adjacent=snapshot is first)
        assert endpoint["status"] == "AVAILABLE"
        assert endpoint["interval_kind"] == kind
        assert endpoint["value"] == close["value"] / prior_close["value"] - 1
        assert endpoint["available_at"] == close["available_at"]
        assert endpoint["observed_at"] == close["observed_at"]
        assert parse_stamp(endpoint["observed_at"]) >= parse_stamp(endpoint["available_at"])
    assert (
        endpoint_return(
            stream[0].observation(0, "close"), current.observation(0, "close"), adjacent=True
        )["status"]
        == "INVALID"
    )
    prior = compare_returns(first.observation(0, "stock_r1m"), first.observation(f, "stock_r1m"))
    later = compare_returns(a, b)
    changes = rolling_change(prior, later)
    assert changes["relative_change_pp"] == pytest.approx(
        100 * (later["relative_return"] - prior["relative_return"])
    )
    assert changes["log_spread_change"] == pytest.approx(later["log_spread"] - prior["log_spread"])


def test_endpoint_return_waits_for_delayed_earlier_close():
    stream = list(snapshots(config(2, 8), window=(0, 4)))
    first, last = (snap.observation(0, "close") for snap in (stream[0], stream[-1]))
    boundary = parse_stamp(last["observed_at"]) + timedelta(days=1)
    first |= {"available_at": stamp(boundary), "observed_at": stamp(boundary)}
    before = endpoint_return(first, last, cutoff=boundary - timedelta(microseconds=1))
    assert (before["status"], before["reason_code"]) == ("MISSING", "ENDPOINT_UNAVAILABLE")
    assert before["available_at"] is None and before["value"] is None
    available = endpoint_return(first, last)
    assert endpoint_return(first, last, cutoff=boundary) == available
    assert available["status"] == "AVAILABLE"
    assert available["available_at"] == available["observed_at"] == stamp(boundary)
    assert available["value"] == last["value"] / first["value"] - 1
    assert available["interval_kind"] == "ENDPOINT_INTERVAL"
    assert available["window_start"] == first["session_date"]
    assert available["window_end"] == available["session_date"] == last["session_date"]
    assert available["source_refs"] == first["source_refs"] + last["source_refs"]


def test_endpoint_return_reconciles_source_observation_clocks_and_cutoff():
    first, last = (snap.observation(0, "close") for snap in snapshots(config(2, 8), window=(0, 2)))
    availability = parse_stamp(last["available_at"])
    observed = parse_stamp(last["observed_at"]) + timedelta(minutes=1)
    first |= {"observed_at": stamp(observed)}
    from_sources = endpoint_return(first, last, cutoff=availability)
    assert from_sources["status"] == "AVAILABLE"
    assert from_sources["available_at"] == stamp(availability)
    assert from_sources["observed_at"] == stamp(observed)
    later = observed + timedelta(microseconds=1)
    assert endpoint_return(first, last, cutoff=later) == from_sources | {
        "observed_at": stamp(later)
    }
    offset_cutoff = later.astimezone(timezone(timedelta(hours=2)))
    assert endpoint_return(first, last, cutoff=offset_cutoff) == endpoint_return(
        first, last, cutoff=later
    )
    del first["observed_at"], last["observed_at"]
    assert endpoint_return(first, last)["observed_at"] == stamp(availability)


def test_csv_contract_roundtrip_financial_withholding_and_coverage(tmp_path):
    case = config(11, 2, warmup=274)
    latest = list(snapshots(case, window=(1, 2)))[0]
    out, receipt = export_snapshot(latest, Catalogue.load(CONTRACTS))
    for kind, width in (("stock", 113), ("etf", 20)):
        payload = out[kind]
        assert not payload.startswith(b"\xef\xbb\xbf") and b"\n" not in payload.replace(
            b"\r\n", b""
        )
        table = list(csv.reader(io.StringIO(payload.decode("utf-8"), newline="")))
        (header,) = csv.reader(
            (CONTRACTS / f"tvie_{kind}_headers.csv").read_text(encoding="utf-8").splitlines()
        )
        assert header == table[0] and all(len(row) == width for row in table)
        qualified = receipt["layouts"][kind]
        assert qualified["rows"] == len(table) - 1 and qualified["width"] == width
        for field, values in zip(qualified["fields"], zip(*table[1:]), strict=True):
            if field["stage"] in {"INTEGRATED", "WITHHELD"} or field["field"] == "industry_factset":
                assert all(v == "" for v in values)
        row = next(
            row for row in table[1:] if row[0] == ("SYN000001" if kind == "stock" else "SPY")
        )
        i = next(
            i
            for i, e in enumerate(latest.entities)
            if e.entity_id == ("listing:SYN000001:XNYS" if kind == "stock" else "fund:SPY")
        )
        mapping = Catalogue.load(CONTRACTS).mappings[kind]
        for item, field in zip(row, mapping, strict=True):
            expected = latest.values.get(field["canonical_binding"])
            if item and expected is not None:
                divisor = 100 if field["adapter_kind"] == "rate" else 1
                assert float(item) / divisor == pytest.approx(expected[i], abs=1e-10, rel=1e-10)
        if kind == "etf":
            assert row[13:17] == ["0", "USD", "0", "USD"]
    out, receipt = export_snapshot(
        latest, Catalogue.load(CONTRACTS), cutoff=latest.session.close_utc
    )
    row = list(csv.reader(out["etf"].decode().splitlines()))[1]
    assert row[3:5] == ["", ""]
    for path in CONTRACTS.glob("tvie*.csv"):
        (tmp_path / path.name).write_bytes(path.read_bytes())
    changed = tmp_path / "tvie_etf_headers.csv"
    changed.write_bytes(changed.read_bytes() + b" ")
    with pytest.raises(ObservationError, match="Unapproved"):
        Catalogue.load(tmp_path)


def digest(stream):
    output = {}
    for row in stream:
        lines = [*row.observations(), *row.fund_rows, *row.memberships, *relative_rows(row)]
        output[row.session.index] = sha256(b"".join(canonical_line(v) for v in lines)).hexdigest()
    return output


@pytest.mark.parametrize("model", ["F0", "F4-R"])
def test_integrated_prefix_reorder_chunk_window_and_checkpoint(model):
    short, medium, long = [config(3, n, 26, model) for n in (30, 60, 250)]
    a = digest(snapshots(short, window=(0, 30)))
    b = digest(snapshots(medium, window=(0, 60)))
    c = digest(snapshots(long, window=(0, 250)))
    assert a == {k: b[k] for k in a} and b == {k: c[k] for k in b}
    reverse = config(3, 30, 26, model, reverse=True)
    assert a == digest(snapshots(reverse, window=(0, 30)))
    assert digest(snapshots(short, window=(18, 27))) == {k: a[k] for k in range(18, 27)}
    assert a == digest(
        snapshots(
            short, window=(0, 30), records=iter_native(short, include_warmup=True, chunk_size=7)
        )
    )

    def market_resume():
        engine = MarketEngine(short)
        yield from opening_records(engine, True)
        for _ in range(3):
            yield from block_records(engine, engine.advance(13), True)
        checkpoint = engine.checkpoint()
        engine = MarketEngine.restore(short, checkpoint)
        for block in engine.blocks(3):
            yield from block_records(engine, block, True)

    assert a == digest(snapshots(short, records=market_resume(), window=(0, 30)))
    wider = config(4, 30, 26, model)
    base = next(snapshots(short, window=(29, 30)))
    added = next(snapshots(wider, window=(29, 30)))
    assert base.observation(0, "adx") == added.observation(0, "adx")
    assert (
        next(r for r in base.fund_rows if r["fund_id"] == "fund:SPY")["close"]
        != next(r for r in added.fund_rows if r["fund_id"] == "fund:SPY")["close"]
    )


def test_holiday_is_not_gap_but_omitted_expected_session_is():
    case = config(2, 24)
    records = list(iter_native(case, include_warmup=True))
    holiday_free = next(snapshots(case, records=iter(records), window=(14, 15)))
    gap = [r for r in records if r[1].get("session_index") != 1]
    affected = next(snapshots(case, records=iter(gap), window=(14, 15)))
    assert holiday_free.observation(0, "rsi")["status"] == "AVAILABLE"
    assert affected.observation(0, "rsi")["status"] == "MISSING"
    corrupted = [
        (t, r | {"early_close": False}) if t == SESSIONS and r["session_index"] == 1 else (t, r)
        for t, r in records
    ]
    with pytest.raises(ObservationError, match="calendar"):
        list(snapshots(case, records=iter(corrupted)))


def test_future_source_does_not_rewrite_completed_snapshot():
    case = config(2, 25)
    history = list(iter_native(case, include_warmup=True))
    changed = []
    for table, row in history:
        if table == BARS and row["session_index"] == 23:
            row = row.copy()
            set_price(row, 600.0)
        changed.append((table, row))
    ordinary = digest(snapshots(case, records=iter(history), window=(20, 25)))
    altered = digest(snapshots(case, records=iter(changed), window=(20, 25)))
    assert {i: ordinary[i] for i in (20, 21, 22)} == {i: altered[i] for i in (20, 21, 22)}
    assert ordinary[23] != altered[23]


def test_conflicting_fund_membership_and_late_input_clocks():
    from dataclasses import replace

    case = config(2, 3)
    engine, quotes = raw_records(case)
    altered = tuple(
        replace(entity, sector_id="sector:XLF") if entity.entity_id == "fund:XLK" else entity
        for entity in case.experiment.universe
    )
    with pytest.raises(ObservationError, match="membership"):
        ObservationCompiler(case.world_id, altered, engine.calendar, -1, quotes)
    compiler = ObservationCompiler(
        case.world_id, case.experiment.universe, engine.calendar, -1, quotes, shares=shares(case)
    )
    source = bars(engine, 0)
    release = engine.calendar.at(1).open_utc + timedelta(minutes=1)
    source[0]["available_at"] = stamp(release)
    session = compiler.advance(0, source)
    assert session.observation(0, "close")["observed_at"] == stamp(release)
    assert session.observation(0, "close", cutoff=session.evaluation_at)["reason_code"] == (
        "SOURCE_AFTER_CUTOFF"
    )
    second = compiler.advance(1, bars(engine, 1))
    assert next(r for r in second.fund_rows if r["fund_id"] == "fund:SPY")["reason_code"] == (
        "PRIOR_CLOSE_UNAVAILABLE"
    )


def test_explicit_observation_window_marks_trailing_expected_session_missing():
    case = config(2, 4)
    raw = [r for r in iter_native(case, include_warmup=True) if r[1].get("session_index") != 3]
    (latest,) = snapshots(case, records=iter(raw), window=(3, 4))
    assert latest.session.index == 3
    assert latest.observation(0, "close")["reason_code"] == "EXPECTED_SESSION_RECORD_MISSING"
