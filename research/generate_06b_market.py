"""Build the fixed market-only SDO-06B A development cohort."""

import argparse
import shutil
import subprocess
from dataclasses import asdict, replace
from pathlib import Path
from time import perf_counter

from s07_s08_response import market_request

from sdo._contracts import canonical_json, digest
from sdo.core import generate
from sdo.market import MarketEngine
from sdo.scenario import Scenario, named_scenario
from sdo.technical import Catalogue


def cohort(world, population=625, sessions=114, *, origin="2023-06-01"):
    seed = int(digest(f"sdo-06b-a-development-v1/{world}".encode())[:32], 16)
    market = market_request(
        population, sessions, 1, seed, f"world:SYN6BA{world}", mode="bars", origin=origin
    )
    cal = market.calendar()
    by_sector = {}
    for listing in market.listings:
        by_sector.setdefault(listing.sector_id, []).append(listing.issuer_id)
    sectors = sorted(by_sector)
    issuer_names = ("sustained-advance", "failed-advance", "pullback-recovery", "failed-recovery")
    marks = ((75, None), (76, 79), (74, 77), (75, 78))
    instances = []
    for j, (name, (begin, turn)) in enumerate(zip(issuer_names, marks, strict=True)):
        eligible = by_sector[sectors[(2 * world + j) % len(sectors)]]
        instances.append(
            (
                name,
                named_scenario(
                    name,
                    issuer=eligible[(11 * world + j) % len(eligible)],
                    start=cal.at(begin).date.isoformat(),
                    turn=cal.at(turn).date.isoformat() if turn is not None else None,
                ),
            )
        )
    for name, begin, kwargs in (
        (
            "sector-rotation",
            84,
            {
                "sectors": (
                    sectors[(2 * world + 5) % len(sectors)],
                    sectors[(2 * world + 6) % len(sectors)],
                )
            },
        ),
        ("market-stress", 87, {}),
    ):
        instances.append(
            (name, named_scenario(name, start=cal.at(begin).date.isoformat(), **kwargs))
        )
    assignments = tuple(
        replace(rule, id=f"{name}-{rule.id}")
        for name, group in instances
        for rule in group.assignments
    )
    return market, Scenario(assignments), seed


def prefix(market, scenario):
    control, intervention = MarketEngine(market), MarketEngine(market, scenario=scenario)
    stop = min(mark.start for mark in intervention.schedules)
    block_length = stop - control.next_index
    first, second = control.advance(block_length), intervention.advance(block_length)
    import numpy as np

    for left, right in zip(first.bars, second.bars, strict=True):
        for field in ("open", "high", "low", "close", "volume"):
            assert np.array_equal(getattr(left, field), getattr(right, field)), field
    return {
        "last_unaffected_index": stop - 1,
        "exact_ohlcv_equal": True,
        "closes_sha256": digest(b"".join(bar.close.tobytes() for bar in first.bars)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    root.mkdir()
    revision, tree = subprocess.check_output(
        ["git", "rev-parse", "HEAD", "HEAD^{tree}"], text=True
    ).splitlines()
    lock = digest(Path("uv.lock").read_bytes())
    catalogue = Catalogue.load(Path("contracts"))
    budget = perf_counter()
    for world in range(1, 4):
        if perf_counter() - budget >= 900 or shutil.disk_usage(root).free < 4 * 2**30:
            print("Stopped at the declared world boundary", flush=True)
            break
        mark = perf_counter()
        market, scenario, seed = cohort(world)
        equality = prefix(market, scenario)
        run = generate(
            market,
            root,
            catalogue,
            revision=revision,
            lock=lock,
            scenario=scenario,
            history="observed",
        )
        record = {
            "run": run.name,
            "world": world,
            "market_seed": seed,
            "generator_revision": revision,
            "generator_tree": tree,
            "dependency_lock": lock,
            "prefix": equality,
            "assignments": [asdict(item) for item in scenario.assignments],
            "manifest_sha256": digest((run / "run_manifest.json").read_bytes()),
            "seconds": perf_counter() - mark,
            "bytes": sum(file.stat().st_size for file in run.rglob("*") if file.is_file()),
        }
        (root / f"world-{world}.json").write_bytes(canonical_json(record) + b"\n")
        print(world, record["seconds"], record["bytes"], flush=True)


if __name__ == "__main__":
    main()
