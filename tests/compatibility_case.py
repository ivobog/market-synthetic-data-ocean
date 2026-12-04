"""Compact deterministic integrated fixture shared by tests and the installed wheel probe."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from pathlib import Path

from technical_case import request

from sdo._contracts import canonical_json
from sdo.calendar import CALENDAR_VERSION, CalendarSpec, SessionCalendar
from sdo.compatibility.dataset import publish_dataset
from sdo.core import generate, verify_run
from sdo.finance.economics import CompanyHistory, Economy
from sdo.information.contracts import InformationModel
from sdo.information.engine import InformationEngine
from sdo.market.spec import MarketConfig
from sdo.technical import Catalogue

ROOT = Path(__file__).resolve().parents[1]
BEFORE = "2021-05-06"
PUBLIC = "2021-05-07"
AFTER = "2021-05-10"
RELEASED = datetime(2021, 5, 7, 20, 30, tzinfo=UTC)
REVISION = "a" * 40
LOCK = "b" * 64


def generate_fixture(output):
    output.mkdir(parents=True, exist_ok=True)
    payload = request(n=11, sessions=3, warmup=2)
    payload["experiment"]["calendar"].update(
        origin=BEFORE, range_start="2019-01-01", range_end="2022-12-30"
    )
    market = MarketConfig.from_json(canonical_json(payload))
    model = Economy(8834, market.world_id, date(2020, 1, 1))
    engine = InformationEngine(
        InformationModel(876, market.world_id),
        SessionCalendar(
            CalendarSpec(
                "XNYS",
                date(2020, 1, 2),
                date(2019, 1, 1),
                date(2022, 12, 30),
                CALENDAR_VERSION,
            )
        ),
    )
    for i, listing in enumerate(market.listings):
        book = CompanyHistory(model, listing.issuer_id, listing.sector_id)
        book.advance(1 if i == 2 else 5)
        if i == 1:
            terminal = book.results[-1]
            book._results[-1] = replace(
                terminal,
                status="DISTRESSED",
                statement_bytes=None,
                distress_at=terminal.period.closing_time,
            )
        actual_times = {date(2021, 1, 1): RELEASED} if i == 0 else None
        engine.add_history(book, actual_times=actual_times)
    calendar = market.calendar()
    engine.advance(calendar.at(2).close_utc + timedelta(minutes=30))
    shares = {
        row.entity_id: engine.issuers[row.issuer_id].shares.benchmark_input(row, calendar.at(-1))
        for row in market.listings
    }
    catalogue = Catalogue.load(ROOT / "contracts")
    base = output / "market"
    base.mkdir()
    native = generate(
        market, base, catalogue, shares=shares, revision=REVISION, lock=LOCK, history="observed"
    )
    _, receipt = verify_run(native, catalogue)
    source = native / "public"
    return publish_dataset(
        output,
        catalogue,
        engine,
        [("reference", source, market, range(3), receipt["manifest_sha256"])],
        REVISION,
        LOCK,
        information_source=sha256(b"deterministic in-memory fixture").hexdigest(),
    )
