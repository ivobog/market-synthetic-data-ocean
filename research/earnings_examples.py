"""Generate review trajectories, native event outcomes and an actual benchmark comparison."""

import argparse
import math
import subprocess
import sys
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

import numpy as np

from sdo._contracts import canonical_json, digest
from sdo.core import generate, verify_run
from sdo.earnings.model import Mechanism, ResponsePolicy
from sdo.earnings.outcomes import measure_outcomes
from sdo.earnings.plan import ResponsePlan
from sdo.identity import RunIdentity
from sdo.market.engine import MarketEngine
from sdo.public_data import FUND_BARS, OBS, json_rows
from sdo.qualification import check_portfolios, check_technical
from sdo.technical import Catalogue

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from earnings_case import config, histories  # noqa: E402

SEED = 418877


def examples(root):
    revision, tree = subprocess.check_output(
        ["git", "rev-parse", "HEAD", "HEAD^{tree}"], text=True
    ).splitlines()
    lock = sha256(Path("uv.lock").read_bytes()).hexdigest()
    for label in ("histories", "disabled", "pead"):
        (root / label).mkdir(parents=True)
    case = config()
    key = digest(
        canonical_json(
            {
                "profile": "04d-representative-v1",
                "economy_seed": 8834,
                "information_seed": 876,
                "quarters": 7,
                "world": case.world_id,
                "issuer_sectors": [(row.issuer_id, row.sector_id) for row in case.listings],
            }
        )
    )
    _, information, shares = histories(
        root / "histories", case, identity=RunIdentity(key, revision, lock)
    )
    catalogue = Catalogue.load(Path("contracts"))
    plans = {
        mode: ResponsePlan(case, information, ResponsePolicy(SEED, mode)) for mode in Mechanism
    }
    ranges = {}
    for sign in (1, -1):
        ranges[str(sign)] = next(
            e
            for e in plans[Mechanism.PEAD].events
            if e.status == "QUALIFIED"
            and 0 <= e.start < case.stop_index - 60
            and sign * e.latent_z > 0
        )
    modes = {}
    raw_outputs = {}
    complete_background, disabled_path = None, None
    publication = {}
    benchmark = None
    for mode in (Mechanism.DISABLED, Mechanism.PEAD):
        run = generate(
            case,
            root / mode.value,
            catalogue,
            shares=shares,
            response=plans[mode],
            revision=revision,
            lock=lock,
            history="observed",
        )
        _, admitted = verify_run(run, catalogue)
        publication[mode.value] = {
            "run": run.name,
            "files": len(admitted["files"]),
            "portfolios": check_portfolios(run),
            "technical": check_technical(run),
            "sample_benchmark": [
                row
                for row in json_rows(run / "public" / FUND_BARS)
                if row["fund_id"] in ("fund:SPY", "fund:IWM", "fund:XLK")
                and row["session_index"] in {item.start for item in ranges.values()}
            ],
            "sample_technical": [
                row
                for row in json_rows(run / "public" / OBS)
                if row["field_id"] in ("sma20", "atr_pct", "rsi14")
                and row["session_index"] in {item.start for item in ranges.values()}
            ],
        }
        if mode == Mechanism.PEAD:
            benchmark = {
                row["session_index"]: math.log1p(row["simple_return"])
                for row in json_rows(run / "public" / FUND_BARS)
                if row["fund_id"] == "fund:SPY" and row["status"] == "AVAILABLE"
            }
    first = case.initial_index + 1
    first_reaction = min(
        event.start for event in plans[Mechanism.PEAD].events if event.status == "QUALIFIED"
    )
    for mode, plan in plans.items():
        outcomes, raw, background = measure_outcomes(
            plan,
            MarketEngine(case, response=plan),
            benchmark_log_returns=benchmark if mode == Mechanism.PEAD else None,
        )
        if complete_background is None:
            complete_background = background
            disabled_path = raw
        assert np.array_equal(background, complete_background)
        assert np.array_equal(
            raw[:, : first_reaction - first], disabled_path[:, : first_reaction - first]
        )
        raw_outputs[mode.value] = outcomes
        windows = {}
        for sign, sample in ranges.items():
            i = next(
                i for i, listing in enumerate(case.listings) if listing.entity_id == sample.listing
            )
            current = next(
                row for row in plan.events if row.packet.event_id == sample.packet.event_id
            )
            indices = range(sample.start - 5, sample.start + 61)
            lag = [ix - sample.start for ix in indices]
            attributable = [
                [
                    asdict(row)
                    for row in plan.at(ix)
                    if row.event_id == sample.packet.event_id and row.listing == sample.listing
                ]
                for ix in indices
            ]
            market_difference = [
                float(raw[i, index - first] - disabled_path[i, index - first]) for index in indices
            ]
            windows[sign] = {
                "lag": lag,
                "event_id": sample.packet.event_id,
                "first_session": sample.packet.first_session,
                "latent_z": current.latent_z,
                "observable_z": current.observable_z,
                "original_own": list(
                    np.cumsum([math.fsum(r["own"] for r in d) for d in attributable])
                ),
                "risk": list(np.cumsum([math.fsum(r["risk"] for r in d) for d in attributable])),
                "market_difference": list(np.cumsum(market_difference)),
                "actual_attribution": attributable,
            }
        modes[mode.value] = windows
    evidence = {
        "candidate": revision,
        "tree": tree,
        "dependency_lock": lock,
        "history_identity": information.identity.as_dict(),
        "history_table_hashes": information.public_payloads,
        "response_seed": SEED,
        "first_reaction_index": first_reaction,
        "paired_exact_background_and_pre_activation": True,
        "profiles": modes,
        "native_outcomes": raw_outputs,
        "public_independent_checks": publication,
        "event_statuses": list(plans[Mechanism.PEAD].receipts(first, case.stop_index)),
        "scope": "Conditional generated paths from one fixed fictional example universe",
    }
    (root / "representative.json").write_bytes(canonical_json(evidence) + b"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    examples(parser.parse_args().output)
