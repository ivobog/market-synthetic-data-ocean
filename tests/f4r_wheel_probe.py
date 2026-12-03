"""Compare advanced scientific output from a core-only installed wheel."""

import json
import sys
from hashlib import sha256
from pathlib import Path

import numpy as np

import sdo
from sdo.market import MarketConfig, canonical_line, iter_native
from sdo.market.records import BARS, VOLATILITY


def main():
    assert Path(sdo.__file__).is_relative_to(sys.prefix)
    cfg = MarketConfig.from_json(Path(sys.argv[1]).read_bytes())
    discrete = sha256()
    values = []
    bars = states = rows = 0
    for table, row in iter_native(cfg, include_warmup=True, private_factors=True, chunk_size=7):
        rows += 1
        if table == BARS:
            bars += 1
            assert 0 < row["low"] <= min(row["open"], row["close"]) <= row["high"]
            assert row["volume"] >= 0 and row["model_version"] == "f4-r-v1"
        if table == VOLATILITY:
            states += 1
            assert row["market_regime"] in (0, 1) and row["variance"] > 0
        discrete.update(
            canonical_line([table, {k: v for k, v in row.items() if type(v) is not float}])
        )
        values.extend(v for _, v in sorted(row.items()) if type(v) is float)
    assert bars == 48 and states == 96
    assert np.all(np.isfinite(values))
    print(
        "F4R_WHEEL_SNAPSHOT "
        + json.dumps(
            {
                "bars": bars,
                "states": states,
                "rows": rows,
                "discrete_sha256": discrete.hexdigest(),
                "numeric_values": values,
            },
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
