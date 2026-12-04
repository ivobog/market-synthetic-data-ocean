"""Installed-wheel smoke for actual causally scheduled publications."""

import json
from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from sdo.calendar import CALENDAR_VERSION, CalendarSpec, SessionCalendar
from sdo.finance.economics import CompanyHistory, Economy
from sdo.identity import RunIdentity
from sdo.information.artifacts import handoff_information, publish_information
from sdo.information.contracts import InformationModel
from sdo.information.engine import InformationEngine
from sdo.information.observations import as_of
from sdo.information.qualification import audit_expected, audit_tape

WORLD = "world:SYNINFOWHEEL"
ISSUER = "issuer:SYN000001"
ORIGIN = date(2020, 1, 1)
CUTOFF = datetime(2021, 9, 21, tzinfo=UTC)


def main():
    calendar = SessionCalendar(
        CalendarSpec(
            "XNYS", date(2020, 1, 2), date(2019, 1, 1), date(2023, 12, 1), CALENDAR_VERSION
        )
    )
    history = CompanyHistory(Economy(8834, WORLD, ORIGIN), ISSUER, "sector:XLK")
    history.advance(6)
    engine = InformationEngine(InformationModel(876, WORLD), calendar)
    engine.add_history(history)
    engine.advance(CUTOFF)
    rows = engine.public_rows(CUTOFF)
    counts = audit_tape(rows, calendar)
    snapshot = as_of(engine, ISSUER, CUTOFF)
    blocks = audit_expected(snapshot["projection_blocks"], snapshot["expected"], rows, CUTOFF)
    assert counts["release"] == 6 and blocks == 2
    assert select_targets(snapshot, "fy1") != select_targets(snapshot, "ntm")
    with TemporaryDirectory() as root:
        folder = Path(root)
        (folder / "hand").mkdir()
        run = publish_information(folder, RunIdentity("a" * 64, "b" * 40, "c" * 64), engine, CUTOFF)
        public = handoff_information(run, folder / "hand")
        assert (public / "dataset_manifest.json").is_file() and not (public / "truth").exists()
    print(
        "INFORMATION_WHEEL_SMOKE " + json.dumps({"projections": blocks, **counts}, sort_keys=True)
    )


def select_targets(snapshot, key):
    return snapshot["expected"][f"{key}_revenue"]["target_periods"]


if __name__ == "__main__":
    main()
