"""Fictional fully declared technical test requests."""

import json
from datetime import UTC, datetime

from sdo.market import MarketConfig
from sdo.technical import ShareCount

SECTORS = "XLK XLF XLE XLV XLI XLY XLP XLC XLB XLU XLRE".split()
ROLES = SECTORS + ["SPY", "QQQ", "IWM"]
KNOWN = datetime(2019, 1, 1, tzinfo=UTC)


def request(n=22, sessions=30, warmup=1, model="F0", seed=883310, *, reverse=False):
    rows = [
        {"kind": "exchange", "entity_id": "exchange:XNYS", "description": "Fictional test venue"}
    ]
    rows.extend(
        {"kind": "sector", "entity_id": f"sector:{role}", "description": f"Fictional {role} sector"}
        for role in SECTORS
    )
    rows.extend(
        {
            "kind": "fund",
            "entity_id": f"fund:{role}",
            "description": f"Synthetic {role} role",
            "sector_id": f"sector:{role}" if role in SECTORS else None,
        }
        for role in ROLES
    )
    exists = {"exists_from": "2019-01-01", "exists_to": None}
    for i in range(n):
        code = f"SYN{i + 1:06d}"
        rows.extend(
            [
                {
                    "kind": "issuer",
                    "entity_id": f"issuer:{code}",
                    "description": "Fictional issuer",
                    **exists,
                },
                {
                    "kind": "listing",
                    "entity_id": f"listing:{code}:XNYS",
                    "issuer_id": f"issuer:{code}",
                    "exchange_id": "exchange:XNYS",
                    "description": f'Fictional {code}, "prototype"',
                    "currency": "USD",
                    "symbol": code,
                    "sector_id": f"sector:{SECTORS[i % len(SECTORS)]}",
                    **exists,
                },
            ]
        )
    if reverse:
        rows.reverse()
    return {
        "schema_version": 1,
        "world_id": "world:SYNTECH",
        "mode": "bars",
        "experiment": {
            "schema_version": 1,
            "seed": seed,
            "stream_version": "sdo-rng-v1",
            "model": {"id": model, "version": "1", "namespace": f"{model.lower()}-technical-v1"},
            "calendar": {
                "mic": "XNYS",
                "version": "sdo-us-regular-v1",
                "origin": "2023-11-22",
                "range_start": "2022-05-01",
                "range_end": "2025-12-31",
            },
            "horizon": sessions,
            "warmup": {"sessions": warmup, "quarters": 0},
            "universe": rows,
        },
    }


def config(*args, **kwargs):
    return MarketConfig.from_json(json.dumps(request(*args, **kwargs)).encode())


def shares(case):
    return {
        row.entity_id: ShareCount(
            1_000_000 + i * 12_345, KNOWN, f"fixture:shares-v1/{row.entity_id}"
        )
        for i, row in enumerate(case.listings)
    }
