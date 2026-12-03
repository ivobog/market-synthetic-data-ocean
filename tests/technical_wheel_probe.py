"""Exercise the installed technical compiler with a qualified sparse export."""

import csv
import io
import json
import math
import sys
from hashlib import sha256
from pathlib import Path

from technical_case import config, shares

import sdo
from sdo.market import canonical_line, iter_native
from sdo.technical import Catalogue, compile_history, export_snapshot, relative_rows


def main():
    assert Path(sdo.__file__).is_relative_to(sys.prefix)
    root = Path(__file__).resolve().parents[1]
    catalogue = Catalogue.load(root / "contracts")
    case = config(11, 2, 274)
    (last,) = compile_history(
        case.world_id,
        case.experiment.universe,
        case.calendar(),
        case.initial_index,
        iter_native(case, include_warmup=True),
        shares=shares(case),
        window=(1, 2),
    )
    export, coverage = export_snapshot(last, catalogue)
    counts = {}
    discrete = sha256()
    floats = []
    for name, width, count in (("stock", 113, 11), ("etf", 20, 14)):
        header, *rows = csv.reader(io.StringIO(export[name].decode("utf-8"), newline=""))
        assert tuple(header) == catalogue.headers[name] and len(rows) == count
        assert all(len(row) == width for row in rows)
        assert coverage["layouts"][name]["rows"] == count
        counts[name] = count
    for row in (
        *last.fund_rows,
        *last.memberships,
        *last.observations(),
        *relative_rows(last),
    ):
        discrete.update(canonical_line({k: v for k, v in row.items() if type(v) is not float}))
        for k, value in sorted(row.items()):
            if type(value) is float:
                assert math.isfinite(value)
                floats.append(value)
    print(
        "TECHNICAL_WHEEL_SNAPSHOT "
        + json.dumps(
            {
                "discrete_sha256": discrete.hexdigest(),
                "numeric_values": floats,
                "rows": counts,
            },
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
