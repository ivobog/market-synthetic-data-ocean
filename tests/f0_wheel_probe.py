"""Smoke and portable scientific snapshot from an installed wheel and fictional input."""

import json
import platform
import sys
from hashlib import sha256
from pathlib import Path

import numpy as np

import sdo
from sdo.market import MarketConfig, iter_native
from sdo.market.records import BARS


def main():
    assert Path(sdo.__file__).is_relative_to(sys.prefix)
    cfg = MarketConfig.from_json(Path(sys.argv[1]).read_bytes())
    digest = sha256()
    numbers = []
    bars = 0
    row_count = 0
    for table, row in iter_native(cfg, include_warmup=True, private_factors=True, chunk_size=5):
        row_count += 1
        if table == BARS:
            bars += 1
            assert row["available_at"].endswith("Z") and row["volume"] >= 0
            assert 0 < row["low"] <= min(row["open"], row["close"])
            assert row["high"] >= max(row["open"], row["close"])
        item = {k: v for k, v in row.items() if type(v) is not float}
        numbers.extend(v for _, v in sorted(row.items()) if type(v) is float)
        digest.update(json.dumps([table, item], sort_keys=True, allow_nan=False).encode())
    assert bars == 48
    assert np.all(np.isfinite(numbers))
    print(
        "F0_WHEEL_SNAPSHOT "
        + json.dumps(
            {
                "discrete_sha256": digest.hexdigest(),
                "numeric_values": numbers,
                "bar_count": bars,
                "row_count": row_count,
                "python": platform.python_version(),
                "numpy": np.__version__,
                "system": platform.system(),
            },
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
