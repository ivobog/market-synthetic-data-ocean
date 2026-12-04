"""Reproducible S10 development pilot; worlds are the replication unit."""

import argparse
import math
import sys
from collections import defaultdict
from pathlib import Path
from statistics import NormalDist

import numpy as np
from s07_s08_response import market_request

from sdo._contracts import canonical_json, digest
from sdo.market.engine import MarketEngine

RULES = {
    "abs_ac1": (0.04, 1),
    "sector_gap": (0.05, 1),
    "stress_gap": (0.10, 1),
    "leverage": (-0.01, -1),
    "tail3_pct": (0.60, 1),
    "raw_abs_ac1": (0.05, -1),
}
TARGETS = {
    "independent_shuffle": "sector_gap",
    "joint_shuffle": "abs_ac1",
    "sector_permutation": "sector_gap",
    "regime_permutation": "stress_gap",
    "reflection": "leverage",
    "gaussianization": "tail3_pct",
}
LEVELS = (0.10, 0.25, 0.50, 1.0)


def correlate(x, y):
    a, b = x - x.mean(axis=0), y - y.mean(axis=0)
    total = np.sqrt((a * a).sum(axis=0) * (b * b).sum(axis=0))
    if np.any(total == 0):
        return None
    return float(np.median((a * b).sum(axis=0) / total))


def diagnose(returns, states):
    rows, n = returns.shape
    width = 11
    left = np.arange(n - width)
    magnitude = abs(returns)
    scale = returns.std(axis=0)
    assert rows > 1 and n > width and np.all(scale > 0)

    def cross(part):
        return correlate(part[:, left], part[:, left + 1])

    contrast = None
    if states is not None and all(np.count_nonzero(states == state) >= 50 for state in (0, 1)):
        contrast = cross(returns[states == 1]) - cross(returns[states == 0])
    return {
        "abs_ac1": correlate(magnitude[:-1], magnitude[1:]),
        "sector_gap": correlate(returns[:, left], returns[:, left + width]) - cross(returns),
        "stress_gap": contrast,
        "leverage": correlate(returns[:-1], magnitude[1:]),
        "tail3_pct": float(100 * (abs((returns - returns.mean(axis=0)) / scale) > 3).mean()),
        "raw_abs_ac1": abs(correlate(returns[:-1], returns[1:])),
    }


def challenge(returns, states, family, strength, seed):
    rng = np.random.Generator(np.random.PCG64(seed))
    rows, n = returns.shape
    selected = rng.permutation(rows)[: int(rows * strength)]
    shuffled = rng.permutation(selected)
    data, regimes = returns.copy(), states.copy()
    if family == "independent_shuffle":
        for i in range(n):
            data[selected, i] = returns[rng.permutation(selected), i]
    elif family == "joint_shuffle":
        data[selected], regimes[selected] = returns[shuffled], states[shuffled]
    elif family == "sector_permutation":
        columns = rng.permutation(n)[: int(n * strength)]
        data[:, columns] = returns[:, rng.permutation(columns)]
    elif family == "regime_permutation":
        regimes[selected] = states[shuffled]
    elif family == "reflection":
        data[selected] = -returns[selected]
    elif family == "gaussianization":
        quantiles = np.array([NormalDist().inv_cdf((i + 0.5) / rows) for i in range(rows)])
        ranks = np.argsort(np.argsort(returns, axis=0, kind="stable"), axis=0, kind="stable")
        shaped = quantiles[ranks] * returns.std(axis=0) + returns.mean(axis=0)
        data = (1 - strength) * returns + strength * shaped
    else:
        raise ValueError("Unknown S10 challenge")
    return data, regimes


def world(seed, model):
    config = market_request(44, 480, 250, seed, f"world:SYNDEV{seed}", model=model)
    blocks = list(MarketEngine(config).blocks(64))
    panel = np.concatenate([x.log_returns for x in blocks], axis=1).T[-480:]
    regimes = (
        None if model != "F4-R" else np.concatenate([x.advanced.regime for x in blocks])[-480:]
    )
    return panel, regimes


def flags(measurements):
    return {
        name: None if measurements[name] is None else (measurements[name] - target) * direction < 0
        for name, (target, direction) in RULES.items()
    }


def bound(k, n):
    """Two-sided 95% Clopper–Pearson intervals by binomial tail inversion."""
    if not n:
        return None

    def invert(predicate):
        lo, hi = 0.0, 1.0
        for _ in range(50):
            mid = (lo + hi) / 2
            if predicate(mid):
                hi = mid
            else:
                lo = mid
        return (lo + hi) / 2

    def cdf(i, p):
        return sum(math.comb(n, j) * p**j * (1 - p) ** (n - j) for j in range(i + 1))

    return [
        0.0 if k == 0 else invert(lambda p: cdf(k - 1, p) < 0.975),
        1.0 if k == n else invert(lambda p: cdf(k, p) < 0.025),
    ]


def pilot(count):
    rows = []
    observed = defaultdict(list)
    intact = []
    for i in range(count):
        seed = 550100 + i
        panel, regimes = world(seed, "F4-R")
        base = flags(diagnose(panel, regimes))
        intact.append(any(flag is True for flag in base.values()))
        rows.append({"seed": seed, "family": "intact", "model": "F4-R", "flags": base})
        for family, metric in TARGETS.items():
            for strength in LEVELS:
                rng = 8800100 + i
                curve = flags(diagnose(*challenge(panel, regimes, family, strength, rng)))
                rows.append(
                    {
                        "seed": seed,
                        "mutation_seed": rng,
                        "family": family,
                        "strength": strength,
                        "target": metric,
                        "flags": curve,
                    }
                )
                support = observed[family, strength]
                if curve[metric] is not None:
                    support.append(curve[metric])
        challenger, labels = world(seed + 2000, "F6")
        rows.append(
            {
                "seed": seed + 2000,
                "family": "independent_challenger",
                "model": "F6",
                "flags": flags(diagnose(challenger, labels)),
            }
        )
    return {
        "status": "NOT_RUN",
        "status_scope": "S10 confirmation",
        "pilot_worlds": count,
        "issuer_count": 44,
        "sessions": 480,
        "warmup": 250,
        "observed_intact_flags": sum(intact),
        "intact_95": bound(sum(intact), len(intact)),
        "curve": [
            {
                "family": key[0],
                "strength": key[1],
                "flags": sum(values),
                "support": len(values),
                "insufficient": count - len(values),
                "ci_95": bound(sum(values), len(values)),
            }
            for key, values in sorted(observed.items())
        ],
        "world_records": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--worlds", type=int, choices=range(2, 9), default=6)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    specification = Path(__file__).with_name("SDO_05A_S10_PROTOCOL.md").read_bytes()
    results = pilot(args.worlds) | {"protocol_sha256": digest(specification), "rules": RULES}
    (output / "s10-pilot.json").write_bytes(canonical_json(results) + b"\n")


if __name__ == "__main__":
    if sys.argv[1:2] == ["confirmation"]:
        from confirm_s10 import main as run_confirmation

        run_confirmation(sys.argv[2:])
    else:
        main()
