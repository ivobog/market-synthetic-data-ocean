"""Regression coverage for the S09 distress-notice admission path."""

from datetime import datetime, timedelta
from importlib import import_module
from pathlib import Path

import pytest

from sdo.finance.economics import CompanyHistory, Economy
from sdo.finance.observations import compile_financial


@pytest.fixture
def study(monkeypatch):
    research = Path(__file__).resolve().parents[1] / "research"
    if not research.is_dir():
        pytest.skip("The source distribution omits the standalone research scripts")
    monkeypatch.syspath_prepend(str(research))
    return import_module("s09_company_variability")


def world_24_history(study, item):
    config = Economy(
        study.seed_for("confirmation", 24), "world:SYNS09C024", study.ORIGIN, capex_sd=0.005
    )
    history = CompanyHistory(config, item.issuer, item.sector)
    history.advance(study.QUARTERS)
    return history


@pytest.mark.parametrize(
    ("issuer_index", "available_at", "value", "completed"),
    (
        (70, "2022-09-02T00:00:00+00:00", 0.23326752810445944, 10),
        (566, "2022-12-03T00:00:00+00:00", 0.36516572870601616, 11),
    ),
)
def test_study_notice_boundary_preserves_completed_statements(
    study, monkeypatch, issuer_index, available_at, value, completed
):
    history = world_24_history(study, tuple(study.inputs())[issuer_index])
    reports = tuple(study.disclosure_fixture(history))
    assert len(reports) == completed
    snapshots = tuple(history.ledger.canonical_records())
    known = datetime.fromisoformat(available_at)
    received = []
    actual_audit = study.audit_observations

    def checked(rows, disclosures, cutoff, *, distress):
        received.append((cutoff, distress))
        return actual_audit(rows, disclosures, cutoff, distress=distress)

    monkeypatch.setattr(study, "audit_observations", checked)
    tick = timedelta(microseconds=1)
    early = study.study_observations(history, known - tick)["revenue_growth_ttm_yoy"]
    assert early["status"] == "AVAILABLE"
    assert early["value"] == pytest.approx(value, rel=1e-12)
    for time in (known, known + tick, study.CUTOFF):
        row = study.study_observations(history, time)["revenue_growth_ttm_yoy"]
        assert (row["value"], row["status"], row["reason_code"]) == (
            None,
            "WITHHELD",
            "TERMINAL_DISTRESS",
        )
    assert [time for time, _ in received] == [known - tick, known, known + tick, study.CUTOFF]
    (terminal,) = [row for row in history.results if row.status == "DISTRESSED"]
    assert all(
        notice.occurred_at == terminal.distress_at and notice.available_at == known
        for _, notice in received
    )
    assert tuple(study.disclosure_fixture(history)) == reports
    assert tuple(history.ledger.canonical_records()) == snapshots


def test_world_keeps_distressed_issuers_and_separate_denominator_masks(study, monkeypatch):
    all_issuers = tuple(study.inputs())
    selected = (*all_issuers[:5], all_issuers[70], all_issuers[566])
    monkeypatch.setattr(study, "inputs", lambda: iter(selected))
    monkeypatch.setattr(study, "POPULATION", len(selected))
    replay = study.world("confirmation", 24)
    counts = replay["counts"]
    assert replay["issuer_count"] == len(selected)
    assert counts["distressed"] == 2 and counts["censored"] == 1
    assert counts["closed"] == len(selected) * study.QUARTERS - 3
    assert counts["revenue:QUALIFIED"] == 5
    assert any(counts.get(f"{field}:DENOMINATOR_DOMAIN", 0) for field in study.GROWTH)
    for field in study.GROWTH:
        assert counts[f"{field}:TERMINAL_DISTRESS"] == 2
        assert counts.get(f"{field}:MISSING_CONSECUTIVE_QUARTERS", 0) == 0
        assert sum(n for key, n in counts.items() if key.startswith(field + ":")) == len(selected)


def test_no_distress_leaves_ordinary_availability_and_missing_reasons(study, monkeypatch):
    item = next(study.inputs())
    history = world_24_history(study, item)
    assert not history.ledger.distressed
    disclosed = tuple(study.disclosure_fixture(history))
    assert study.study_observations(history, audit=True) == compile_financial(
        history.config.world, history.issuer, study.CUTOFF, disclosed
    )
    monkeypatch.setattr(study, "inputs", lambda: iter((item,)))
    monkeypatch.setattr(study, "POPULATION", 1)
    normal = study.world("confirmation", 24)
    assert normal["counts"]["revenue:QUALIFIED"] == 1
    assert not any("TERMINAL_DISTRESS" in key for key in normal["counts"])

    monkeypatch.setattr(study, "QUARTERS", 4)
    short = study.world("confirmation", 24)["counts"]
    for field in study.GROWTH:
        assert short[f"{field}:MISSING_CONSECUTIVE_QUARTERS"] == 1
        assert f"{field}:TERMINAL_DISTRESS" not in short
        assert f"{field}:DENOMINATOR_DOMAIN" not in short
