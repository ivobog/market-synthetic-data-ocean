"""Use one small, canonical fictional example as the integration starting point."""

import json
from pathlib import Path

from sdo.market import MarketConfig

EXAMPLE = Path(__file__).with_name("fixtures") / "f0_example.json"


def config(*, horizon=None, warmup=None, seed=None, mode=None, f0=None, change=None):
    raw = json.loads(EXAMPLE.read_bytes())
    if horizon is not None:
        raw["experiment"]["horizon"] = horizon
    if warmup is not None:
        raw["experiment"]["warmup"]["sessions"] = warmup
    if seed is not None:
        raw["experiment"]["seed"] = seed
    if mode is not None:
        raw["mode"] = mode
    if f0 is not None:
        raw["f0"] = f0
    if change is not None:
        change(raw)
    return MarketConfig.from_json(json.dumps(raw).encode())
