"""Small real 04C artifacts and fixed-origin market variants shared by installed-wheel checks."""

from datetime import date, timedelta
from functools import cache

from technical_case import request

from sdo._contracts import canonical_json
from sdo.calendar import CALENDAR_VERSION, CalendarSpec, SessionCalendar
from sdo.earnings.admission import admit_history
from sdo.finance.economics import CompanyHistory, Economy
from sdo.identity import RunIdentity
from sdo.information.artifacts import publish_information
from sdo.information.contracts import InformationModel
from sdo.information.engine import InformationEngine
from sdo.market import MarketConfig

WORLD = "world:SYNTECH"
IDENTITY = RunIdentity("e" * 64, "d" * 40, "c" * 64)


@cache
def config(model="F0", *, n=3, sessions=210, warmup=274, reverse=False):
    payload = request(
        n=n, sessions=sessions, warmup=warmup, model=model, seed=8834, reverse=reverse
    )
    payload["experiment"]["calendar"].update(origin="2021-02-16", range_start="2019-01-01")
    for row in payload["experiment"]["universe"]:
        if row["kind"] == "listing":
            row["sector_id"] = "sector:XLK"
    return MarketConfig.from_json(canonical_json(payload))


def histories(path, case, *, changes=None, identity=IDENTITY):
    clock = SessionCalendar(
        CalendarSpec(
            "XNYS", date(2020, 1, 2), date(2019, 1, 1), date(2026, 12, 31), CALENDAR_VERSION
        )
    )
    engine = InformationEngine(InformationModel(876, WORLD), clock)
    for listing in case.listings:
        book = CompanyHistory(
            Economy(8834, WORLD, date(2020, 1, 1)), listing.issuer_id, listing.sector_id
        )
        book.advance(7)
        engine.add_history(book, actual_times=(changes or {}).get(listing.issuer_id))
    cutoff = clock.on(date(2022, 2, 9)).close_utc + timedelta(minutes=30)
    engine.advance(cutoff)
    artifact = publish_information(path, identity, engine, cutoff, include_observations=False)
    admitted = admit_history(artifact, expected_identity=identity)
    earliest = case.calendar().at(case.initial_index + 1)
    shares = {
        row.entity_id: engine.issuers[row.issuer_id].shares.benchmark_input(row, earliest)
        for row in case.listings
    }
    return artifact, admitted, shares
