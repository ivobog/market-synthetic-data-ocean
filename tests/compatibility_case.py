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
from sdo.earnings.admission import admit_history
from sdo.earnings.model import ResponsePolicy
from sdo.earnings.plan import ResponsePlan
from sdo.finance.economics import CompanyHistory, Economy
from sdo.identity import RunIdentity
from sdo.information.artifacts import publish_information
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


def generate_fixture(
    output,
    *,
    released=RELEASED,
    mechanism=None,
    observe=None,
    revision=REVISION,
    lock=LOCK,
    population=11,
    sessions=3,
    selected=None,
    reverse=False,
    market_seed=883310,
    scenario=None,
    world_id=None,
):
    output.mkdir(parents=True, exist_ok=True)
    payload = request(n=population, sessions=sessions, warmup=2, seed=market_seed, reverse=reverse)
    if world_id is not None:
        payload["world_id"] = world_id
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
    books = []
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
        actual_times = {date(2021, 1, 1): released} if i == 0 else None
        engine.add_history(book, actual_times=actual_times)
        books.append(book)
    calendar = market.calendar()
    cutoff = calendar.at(sessions - 1).close_utc + timedelta(minutes=30)
    engine.advance(cutoff)
    shares = {
        row.entity_id: engine.issuers[row.issuer_id].shares.benchmark_input(row, calendar.at(-1))
        for row in market.listings
    }
    catalogue = Catalogue.load(ROOT / "contracts")
    base = output / "market"
    base.mkdir()
    response = None
    if mechanism is not None:
        info_dir = output / "information-source"
        info_dir.mkdir()
        identity = RunIdentity("e" * 64, revision, lock)
        info = publish_information(info_dir, identity, engine, cutoff, include_observations=False)
        response = ResponsePlan(
            market,
            admit_history(info, expected_identity=identity),
            ResponsePolicy(418877, mechanism),
        )
    native = generate(
        market,
        base,
        catalogue,
        shares=shares,
        scenario=scenario,
        revision=revision,
        lock=lock,
        history="observed",
        response=response,
    )
    _, receipt = verify_run(native, catalogue)
    if observe is not None:
        observe(books, engine, native, market, cutoff)
    source = native / "public"
    return publish_dataset(
        output,
        catalogue,
        engine,
        [
            (
                "reference",
                source,
                market,
                range(sessions) if selected is None else selected,
                receipt["manifest_sha256"],
            )
        ],
        revision,
        lock,
        information_source=sha256(b"deterministic in-memory fixture").hexdigest(),
    )
