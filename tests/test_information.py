"""Deterministic causal, vintage and public-boundary information qualification."""

import json
import subprocess
import sys
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256

import pytest
from technical_case import config as technical_config

from sdo._contracts import canonical_json
from sdo.artifacts import ArtifactError
from sdo.calendar import CALENDAR_VERSION, CalendarSpec, SessionCalendar
from sdo.finance import economics
from sdo.finance.economics import AnnualRevenue, CompanyHistory, Economy, Innovation
from sdo.finance.history import CompanyInput, HistoryRequest, publish_histories
from sdo.finance.model import stamp, time_from_record
from sdo.finance.observations import ClosingQuote
from sdo.identity import RunIdentity
from sdo.information.artifacts import (
    MANIFEST,
    handoff_information,
    publish_information,
    validate_public_record,
    verify_information,
)
from sdo.information.contracts import (
    Event,
    Forecast,
    InformationError,
    InformationModel,
    TimestampQueue,
)
from sdo.information.engine import InformationEngine
from sdo.information.estimates import consensus, surprise
from sdo.information.observations import as_of, observation_clocks
from sdo.information.qualification import audit_expected, audit_tape
from sdo.information.scheduling import ScheduleChange, event_clock, ordinary_announcement
from sdo.public_data import seal_manifest

WORLD = "world:SYNTECH"
ISSUER = "issuer:SYN000001"
ORIGIN = date(2020, 1, 1)
AT = datetime(2021, 9, 21, tzinfo=UTC)
MODEL = InformationModel(876, WORLD)
IDENTITY = RunIdentity("a" * 64, "b" * 40, "c" * 64)


@pytest.fixture(scope="module")
def calendar():
    return SessionCalendar(
        CalendarSpec(
            "XNYS", date(2020, 1, 2), date(2019, 1, 1), date(2028, 12, 31), CALENDAR_VERSION
        )
    )


def history(issuer=ISSUER, quarters=6, facility=()):
    book = CompanyHistory(Economy(8834, WORLD, ORIGIN), issuer, "sector:XLK", facility)
    book.advance(quarters)
    return book


def engine(calendar, *histories, **kwargs):
    result = InformationEngine(MODEL, calendar)
    for book in histories:
        result.add_history(book, **kwargs)
    return result


def select(rows, kind, target=None):
    return [r for r in rows if r["kind"] == kind and (target is None or r.get("target") == target)]


def test_queue_orders_by_phase_then_stable_event_id():
    now = AT
    queue = TimestampQueue()
    once = [
        Event.make(now, "release", ISSUER, "q"),
        Event.make(now, "early", "issuer:SYN000002", "q"),
        Event.make(now, "early", ISSUER, "q"),
        Event.make(now - timedelta(seconds=1), "revision", ISSUER, "before"),
    ]
    for event in once:
        queue.add(event)
    assert list(queue.consume(now)) == [once[3], once[2], once[1], once[0]]
    with pytest.raises(InformationError, match="retroactive"):
        queue.add(Event.make(now, "early", ISSUER, "older"))


def test_regular_release_weekend_holiday_dst_and_early_close(calendar):
    winter = calendar.on(date(2024, 3, 8))
    dst = calendar.on(date(2024, 3, 11))
    assert winter.open_utc.hour == 14 and dst.open_utc.hour == 13
    before = event_clock(calendar, datetime(2024, 3, 11, 13, tzinfo=UTC))
    assert before["phase"] == "before_open"
    assert before["first_affected_session"] == "2024-03-11"
    assert before["executable_not_before"] == "2024-03-11T13:30:00Z"
    early = calendar.on(date(2024, 11, 29))
    assert early.early_close and early.close_utc.hour == 18
    after = event_clock(calendar, datetime(2024, 11, 29, 18, 30, tzinfo=UTC))
    assert after["phase"] == "after_close" and after["first_affected_session"] == "2024-12-02"
    assert observation_clocks(early) == (
        datetime(2024, 11, 29, 18, 20, tzinfo=UTC),
        datetime(2024, 11, 29, 18, 25, tzinfo=UTC),
    )
    for at in (
        early.open_utc,
        early.close_utc,
        datetime(2024, 11, 28, 12, tzinfo=UTC),
        datetime(2024, 11, 30, 12, tzinfo=UTC),
    ):
        with pytest.raises(InformationError, match="Unsupported"):
            event_clock(calendar, at)
    from sdo.finance.model import FiscalQuarter

    candidates = [
        FiscalQuarter.from_start(date(y, m, 1)) for y in range(2020, 2026) for m in (1, 4, 7, 10)
    ]
    weekend = next(p for p in candidates if (p.end + timedelta(days=35)).weekday() >= 5)
    offset = int(MODEL.stream("schedule", ISSUER, "session-offset").integers(0, 11))
    start = calendar.next(weekend.end + timedelta(days=35))
    tracked = calendar.release_timing(ordinary_announcement(MODEL, calendar, ISSUER, weekend))
    assert calendar.on(tracked.session_date).index - start.index == offset
    assert calendar.next(date(2024, 7, 4)).date == date(2024, 7, 5)


def test_full_information_view_uses_releases_and_distinct_targets(calendar):
    book = engine(calendar, history())
    book.advance(AT)
    rows = book.public_rows(AT)
    assert audit_tape(rows, calendar)["release"] == 6
    first = select(rows, "signal", "2020-01-01")
    assert any(row["stage"] == "early" and row["status"] == "MISSING" for row in first)
    assert any(row["stage"] == "late" and row["status"] == "AVAILABLE" for row in first)
    assert all(b["classification"] == "GUIDANCE_REPROCESSING" for b in select(rows, "revision"))
    snap = as_of(book, ISSUER, AT)
    assert audit_expected(snap["projection_blocks"], snap["expected"], rows, AT) == 2
    assert (
        snap["expected"]["fy1_revenue"]["target_periods"]
        != (snap["expected"]["ntm_revenue"]["target_periods"])
    )
    mutated = dict(snap["expected"])
    mutated["ntm_revenue"] = mutated["fy1_revenue"]
    with pytest.raises(InformationError, match="forecast flow"):
        audit_expected(snap["projection_blocks"], mutated, rows, AT)
    credit = book.disclosed_credit(ISSUER, AT)
    assert [item.fiscal_year for item in credit] == [2020]
    assert credit[0].available_at > datetime(2021, 1, 1, tzinfo=UTC)


def analyst(
    at,
    name,
    version,
    *,
    published=None,
    withdrawn=False,
    supersedes=None,
    basis="sdo-basic-fixed-share-forecast-v1",
    target=date(2020, 10, 1),
    eps=0.15,
):
    return Forecast(
        WORLD,
        ISSUER,
        name,
        target,
        version,
        at,
        published or at,
        None if withdrawn else 30000,
        None if withdrawn else eps * 10000,
        None if withdrawn else eps,
        10000,
        (f"shares:{ISSUER}:opening",),
        supersedes=supersedes,
        withdrawn=withdrawn,
        basis=basis,
    )


def test_actual_frozen_consensus_skips_equal_later_and_late_publication(calendar):
    fiscal = date(2020, 10, 1)
    release = datetime(2021, 2, 12, 14, tzinfo=UTC)
    micro = timedelta(microseconds=1)
    subject = engine(calendar, history(), actual_times={fiscal: release})
    added = (
        analyst(release - micro, "adv_before", "eligible"),
        analyst(release, "adv_equal", "excluded", eps=90),
        analyst(release + micro, "adv_after", "excluded", eps=90),
        analyst(release - micro, "adv_late_pub", "excluded", published=release + micro, eps=90),
    )
    for row in added:
        subject.add_forecast(row)
    subject.advance(release)
    frozen = [
        r
        for r in select(subject.public_rows(release), "consensus", fiscal.isoformat())
        if r["metric"] == "basic_eps" and r["cutoff"] == stamp(release)
    ][0]
    assert added[0].id in frozen["forecast_refs"]
    assert all(r.id not in frozen["forecast_refs"] for r in added[1:])
    subject.advance(release + timedelta(days=10))
    assert frozen in subject.public_rows(release + timedelta(days=10))
    audit_tape(subject.public_rows(release + timedelta(days=10)), calendar)


def test_consensus_withdrawal_duplicate_basis_stale_and_floor():
    at = datetime(2020, 11, 12, tzinfo=UTC)
    prior = analyst(at - timedelta(days=4), "a", "early")
    withdrawn = analyst(at, "a", "withdrawn", withdrawn=True, supersedes=prior.id)
    foreign = analyst(at, "b", "other", basis="different-basis")
    stale = analyst(at - timedelta(days=18), "c", "previous", target=date(2020, 7, 1))
    scope = ISSUER, prior.target, at, "basic_eps"
    assert consensus((foreign, stale, prior, withdrawn), *scope)["status"] == "MISSING"
    assert consensus((foreign, stale, prior, withdrawn), *scope, strict=True)["analyst_count"] == 1
    with pytest.raises(InformationError, match="duplicate"):
        consensus((prior, replace(prior, net_income=2000, basic_eps=0.2)), *scope)
    near = consensus((replace(prior, net_income=-10, basic_eps=-0.001),), *scope)
    packet = surprise(0.05, near, "basic_eps")
    assert packet["raw"] == pytest.approx(0.051) and packet["relative"] is None
    assert packet["loss_crossing"] and packet["denominator_status"] == "NEAR_ZERO_CONSENSUS"
    ordinary_loss = surprise(
        0.05, consensus((replace(prior, net_income=-2000, basic_eps=-0.2),), *scope), "basic_eps"
    )
    assert ordinary_loss["relative"] == 1.25 and ordinary_loss["loss_crossing"]


def test_schedule_change_unknown_actual_and_historical_price_clock(calendar):
    from sdo.finance.model import FiscalQuarter

    target = date(2020, 10, 1)
    original = ordinary_announcement(MODEL, calendar, ISSUER, FiscalQuarter.from_start(target))
    known = datetime(2021, 1, 22, 15, tzinfo=UTC)
    new_at = datetime(2021, 2, 26, 21, 30, tzinfo=UTC)
    change = ScheduleChange(ISSUER, target, known, new_at, "revised")
    pending = engine(calendar, history(), changes=(change,), actual_times={target: None})
    pending.advance(AT)
    old = as_of(pending, ISSUER, known - timedelta(seconds=1))["upcoming"]
    new = as_of(pending, ISSUER, known)["upcoming"]
    assert old["planned_at"] == stamp(original) and new["planned_at"] == stamp(new_at)
    assert not select(pending.public_rows(AT), "release", target.isoformat())

    observed = engine(calendar, history(), changes=(change,), actual_times={target: new_at})
    observed.advance(new_at)
    session = calendar.on(new_at.date())
    listing = technical_config(n=1).listings[0]
    price = ClosingQuote(
        WORLD, listing, session, "30.25", session.close_utc + timedelta(minutes=20), "quote:fixture"
    )
    joined = as_of(observed, ISSUER, new_at, quote=price)
    assert joined["quote"]["predates_latest_release"]
    assert joined["quote"]["available_at"] == "2021-02-26T21:20:00Z"
    assert joined["latest_release_ref"] is not None
    with pytest.raises(InformationError, match="Unsupported"):
        engine(calendar, history(), actual_times={target: session.open_utc + timedelta(minutes=1)})


def test_paired_late_demand_and_future_schedule_challenges(calendar, monkeypatch):
    source = history()
    target = date(2021, 1, 1)
    original = economics.quarterly_innovation

    def changed(config, issuer, sector, period):
        row = original(config, issuer, sector, period)
        return replace(row, late=0.15) if period.start == target else row

    monkeypatch.setattr(economics, "quarterly_innovation", changed)
    variant = history()
    a, b = engine(calendar, source), engine(calendar, variant)
    a.advance(AT)
    b.advance(AT)
    release = select(a.public_rows(AT), "release", target.isoformat())[0]
    from sdo.finance.model import time_from_record

    t = time_from_record(release["actual_at"])
    early = t - timedelta(microseconds=1)
    assert a.tape.at(early) == b.tape.at(early)
    assert canonical_json(as_of(a, ISSUER, early)) == canonical_json(as_of(b, ISSUER, early))
    lrows, rrows = a.public_rows(t), b.public_rows(t)
    assert select(lrows, "consensus") == select(rrows, "consensus")
    assert select(lrows, "report", target.isoformat()) != select(
        rrows, "report", target.isoformat()
    )
    assert select(lrows, "surprise", target.isoformat()) != select(
        rrows, "surprise", target.isoformat()
    )
    next_session = calendar.next(t.date())
    later = next_session.close_utc + timedelta(minutes=30)
    delayed = engine(calendar, source, actual_times={target: later})
    delayed.advance(AT)
    assert a.tape.at(early) == delayed.tape.at(early)
    assert not select(delayed.public_rows(t), "report", target.isoformat())
    assert select(delayed.public_rows(later), "report", target.isoformat())
    assert audit_tape(rrows, calendar)["release"] > 0


def test_replay_partitions_entity_insertion_and_12_24_prefix(calendar):
    small = history(quarters=12)
    large = history(quarters=24)
    extra = history("issuer:SYN000002", 12)
    left, right = engine(calendar, small), engine(calendar, extra, large)
    left.advance(AT - timedelta(days=100))
    checkpoint = left.checkpoint()
    restored = engine(calendar, small)
    restored.replay_to(checkpoint)
    for obj in (left, restored, right):
        obj.advance(AT)
    assert left.checkpoint() == restored.checkpoint()
    assert left.tape.at(AT, ISSUER) == right.tape.at(AT, ISSUER)
    assert as_of(left, ISSUER, AT) == as_of(right, ISSUER, AT)
    forward = engine(calendar, large, extra)
    forward.advance(AT)
    assert right.checkpoint() == forward.checkpoint()


def test_sealed_financial_history_reuses_identical_information(calendar, tmp_path):
    source = history()
    request = HistoryRequest(source.config, (CompanyInput(ISSUER, source.sector),), 6)
    lock, revision = IDENTITY.dependency_lock_sha256, IDENTITY.generator_revision
    path = publish_histories(tmp_path, request, revision, lock)
    cold, reused = engine(calendar, source), engine(calendar)
    reused.add_sealed_history(path, request, revision, lock)
    for item in (cold, reused):
        item.advance(AT)
    assert cold.checkpoint() == reused.checkpoint()
    assert as_of(cold, ISSUER, AT) == as_of(reused, ISSUER, AT)
    with pytest.raises(ArtifactError):
        engine(calendar).add_sealed_history(path, replace(request, quarters=7), revision, lock)


def test_distress_notice_preserves_history_and_withholds_at_arrival(calendar, monkeypatch):
    at = datetime(2020, 1, 1, tzinfo=UTC)
    facility = (AnnualRevenue(ISSUER, 2019, 0, at, "fixture:zero-capacity"),)
    original = economics.quarterly_innovation

    def changed(config, issuer, sector, period):
        return (
            Innovation(2.0, 0.0, -1.0, 1.0, 0.0, 0.0, 0.0)
            if period.start >= date(2021, 4, 1)
            else original(config, issuer, sector, period)
        )

    monkeypatch.setattr(economics, "quarterly_innovation", changed)
    book = history(facility=facility)
    terminal = next(row for row in book.results if row.status == "DISTRESSED")
    availability = terminal.distress_at + timedelta(days=35)
    subject = engine(calendar, book)
    subject.advance(AT)
    before = availability - timedelta(microseconds=1)
    assert as_of(subject, ISSUER, before)["actual"]["revenue_ttm"]["status"] == "AVAILABLE"
    assert as_of(subject, ISSUER, availability)["actual"]["revenue_ttm"]["reason_code"] == (
        "TERMINAL_DISTRESS"
    )
    assert len(subject.report_history(ISSUER, AT)) == 5
    assert not select(subject.public_rows(AT), "report", terminal.period.id)


def test_private_closing_distress_keeps_next_quarter_public_prefix(calendar):
    healthy = history()
    terminal = history()
    last = terminal.results[-1]
    # An explicit evaluator fixture for permitted distress at fiscal closure.
    terminal._results[-1] = replace(
        last, status="DISTRESSED", statement_bytes=None, distress_at=last.period.closing_time
    )
    available = last.period.closing_time + timedelta(days=35)
    earlier = available - timedelta(microseconds=1)
    a, b = engine(calendar, healthy), engine(calendar, terminal)
    a.advance(AT)
    b.advance(AT)
    assert a.tape.at(earlier) == b.tape.at(earlier)
    assert as_of(a, ISSUER, earlier) == as_of(b, ISSUER, earlier)
    assert as_of(b, ISSUER, available)["upcoming"] is None
    assert select(b.public_rows(available), "distress")
    assert not select(b.public_rows(AT), "report", last.period.id)


def test_foreign_source_rejected_by_actual_forecast_admission(calendar):
    other = "issuer:SYN000002"
    subject = engine(calendar, history(), history(other))
    when = datetime(2021, 1, 23, 15, tzinfo=UTC)
    row = replace(analyst(when, "external_1", "initial"), sources=(f"shares:{other}:opening",))
    subject.add_forecast(row)
    with pytest.raises(InformationError, match="forecast source"):
        subject.advance(AT)


def test_information_handoff_denies_truth_and_actual_isolation(calendar, tmp_path):
    subject = engine(calendar, history())
    subject.advance(AT)
    source = publish_information(tmp_path, IDENTITY, subject, AT)
    target = handoff_information(source, tmp_path)
    manifest = verify_information(target)
    assert (source / "truth/information_lineage.json").is_file()
    assert not (target / "truth").exists()
    assert all(p["path"].startswith("native/information/") for p in manifest["files"])
    row = select(subject.public_rows(AT), "report")[0]
    with pytest.raises((ArtifactError, ValueError)):
        validate_public_record("report", row | {"income": row["income"] | {"late_demand": 1}})
    with pytest.raises((ArtifactError, ValueError)):
        validate_public_record("report", row | {"supersedes": "truth/demand.json"})
    if sys.platform != "linux":
        print('INFORMATION_ISOLATION {"status":"BLOCKED","platform":"native-Windows"}')
        return
    runner = (
        "from pathlib import Path; from sdo.isolation import restrict_to; import sys,json\n"
        "root,truth=map(Path,sys.argv[1:]); abi=restrict_to(root)\n"
        "public=json.loads((root/'dataset_manifest.json').read_bytes())\n"
        "with (root/'native/information/report.jsonl').open('rb') as f:\n"
        " assert json.loads(f.readline())['kind']=='report'\n"
        "try:\n truth.read_bytes()\n"
        "except PermissionError:\n print(json.dumps(dict(status='PASS',abi=abi,truth='DENIED',"
        "public=public['contract_id'])))\n"
        "else:\n raise AssertionError('Evaluator records accessible')\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", runner, str(target), str(source / "truth/information_lineage.json")],
        check=True,
        capture_output=True,
        text=True,
        cwd=tmp_path,
    )
    assert json.loads(result.stdout)["truth"] == "DENIED"
    print("INFORMATION_ISOLATION " + result.stdout.strip())


def _reseal_information(public, table, mutate):
    path = f"native/information/{table}.jsonl"
    rows = [json.loads(line) for line in (public / path).read_bytes().splitlines()]
    mutate(rows)
    payload = b"".join(canonical_json(row) + b"\n" for row in rows)
    (public / path).write_bytes(payload)
    manifest_path = public / MANIFEST
    manifest = json.loads(manifest_path.read_bytes())
    manifest.pop("manifest_sha256")
    entry = next(row for row in manifest["files"] if row["path"] == path)
    entry.update(size=len(payload), sha256=sha256(payload).hexdigest(), records=len(rows))
    manifest_path.write_bytes(seal_manifest(manifest))


@pytest.mark.parametrize(
    ("actual", "phase", "affected", "execute"),
    [
        ("2021-03-15T13:00:00Z", "before_open", "2021-03-15", "2021-03-15T13:30:00Z"),
        ("2021-03-12T21:30:00Z", "after_close", "2021-03-15", "2021-03-15T13:30:00Z"),
        ("2024-07-03T17:30:00Z", "after_close", "2024-07-05", "2024-07-05T13:30:00Z"),
        ("2024-11-29T18:30:00Z", "after_close", "2024-12-02", "2024-12-02T14:30:00Z"),
    ],
)
def test_public_admission_qualified_execution_across_session_boundaries(
    calendar, tmp_path, actual, phase, affected, execute
):
    when = time_from_record(actual)
    subject = engine(calendar, history(quarters=1), actual_times={ORIGIN: when})
    subject.advance(when)
    (row,) = select(subject.public_rows(when), "release")
    assert (row["phase"], row["first_affected_session"], row["executable_not_before"]) == (
        phase,
        affected,
        execute,
    )
    assert row["planned_at"] != actual
    source = publish_information(tmp_path, IDENTITY, subject, when)
    manifest = verify_information(source / "public")
    target = handoff_information(source, tmp_path)
    for entry in manifest["files"]:
        assert (target / entry["path"]).read_bytes() == (
            source / "public" / entry["path"]
        ).read_bytes()


@pytest.mark.parametrize(
    ("case", "error"),
    [
        ("same_day", "first_affected_session"),
        ("affected", "first_affected_session"),
        ("phase", "release phase"),
        ("executable", "executable_not_before"),
        ("observed", "publication clocks"),
        ("intraday", "Unqualified public release clock"),
        ("missing_report", "public report source"),
        ("foreign_report", "public report source"),
        ("future_report", "public report source"),
        ("wrong_consensus", "frozen release consensus"),
        ("non_strict_consensus", "frozen release consensus"),
        ("missing_guidance", "public guidance source"),
        ("future_guidance", "public guidance source"),
        ("future_surprise", "public surprise source"),
        ("wrong_surprise", "release surprise"),
        ("revision_time", "revision target or publication clock"),
    ],
)
def test_public_admission_and_handoff_reject_resealed_release_mutations(
    calendar, tmp_path, case, error
):
    other = "issuer:SYN000002"
    subject = engine(calendar, history(), history(other))
    subject.advance(AT)
    rows = subject.public_rows(AT)
    release = next(
        row for row in select(rows, "release", ORIGIN.isoformat()) if row["issuer_id"] == ISSUER
    )
    assert release["actual_at"] == "2020-05-07T20:30:00Z" and release["phase"] == "after_close"
    later = stamp(time_from_record(release["public_at"]) + timedelta(minutes=1))
    edits = {
        "same_day": {
            "first_affected_session": "2020-05-07",
            "executable_not_before": "2020-05-07T13:30:00Z",
        },
        "affected": {"first_affected_session": "2020-05-11"},
        "phase": {"phase": "before_open"},
        "executable": {"executable_not_before": "2020-05-08T13:30:01Z"},
        "observed": {"observed_at": later},
        "intraday": {"actual_at": "2020-05-07T18:00:00Z"},
        "missing_report": {"report_ref": f"report:{ISSUER}:2020-01-01:missing"},
        "foreign_report": {"report_ref": f"report:{other}:2020-01-01:initial"},
        "wrong_consensus": {"consensus_refs": release["consensus_refs"][:3]},
        "missing_guidance": {"guidance_refs": [f"guidance:{ISSUER}:2020-01-01:missing"]},
    }
    table, ref, change = "release", release["record_id"], edits.get(case)
    if case == "future_report":
        table, ref, change = "report", release["report_ref"], {"public_at": later}
    if case == "non_strict_consensus":
        table, ref, change = "consensus", release["consensus_refs"][0], {"strictly_earlier": False}
    if case == "future_guidance":
        table, ref, change = "guidance", release["guidance_refs"][0], {"public_at": later}
    if case in ("future_surprise", "wrong_surprise"):
        table, ref = "surprise", release["surprise_refs"][0]
        change = (
            {"public_at": later}
            if case == "future_surprise"
            else {"actual_ref": release["guidance_refs"][0]}
        )
    if case == "revision_time":
        revision = select(rows, "revision")[0]
        table, ref, change = (
            "revision",
            revision["record_id"],
            {"public_at": stamp(time_from_record(revision["public_at"]) + timedelta(minutes=1))},
        )
    source = publish_information(tmp_path, IDENTITY, subject, AT)
    _reseal_information(
        source / "public",
        table,
        lambda records: next(row for row in records if row["record_id"] == ref).update(change),
    )
    with pytest.raises(ArtifactError, match=error):
        verify_information(source / "public")
    with pytest.raises(ArtifactError, match=error):
        handoff_information(source, tmp_path)
