"""Frozen sequential S10 confirmation, separate from the retained pilot."""

import argparse
import platform
import shutil
import subprocess
from pathlib import Path
from secrets import randbits
from statistics import fmean, median, stdev
from tempfile import mkdtemp
from time import perf_counter

import numpy as np
from benchmark_research_access import counters
from qualification_challenges import LEVELS, RULES, TARGETS, bound, challenge, diagnose, flags
from s07_s08_response import market_request

from sdo._contracts import canonical_json, digest, strict_json
from sdo.market.engine import MarketEngine
from sdo.public_data import seal_manifest

PROTOCOL = "sdo-05b-s10-confirmation-v1"
POPULATION, SESSIONS, WARMUP = 625, 1000, 500
REFERENCE, CHALLENGER = 80, 20


def identity():
    root = Path(__file__).resolve().parents[1]
    revision, tree = subprocess.check_output(
        ["git", "rev-parse", "HEAD", "HEAD^{tree}"], cwd=root, text=True
    ).splitlines()
    dirty = subprocess.check_output(["git", "status", "--porcelain"], cwd=root)
    if dirty:
        raise ValueError("Freeze and run confirmation from a clean checkout")
    files = (
        "research/SDO_05A_S10_PROTOCOL.md",
        "research/SDO_05B_SCIENCE.md",
        "research/qualification_challenges.py",
        "research/confirm_s10.py",
        "uv.lock",
    )
    return {
        "revision": revision,
        "tree": tree,
        "source_sha256": {name: digest((root / name).read_bytes()) for name in files},
    }


def freeze(path):
    """Draw evaluator-held lanes from OS entropy and seal the complete planned cohort."""
    state = identity()
    rows = []
    for model, count in (("F4-R", REFERENCE), ("F6", CHALLENGER)):
        for index in range(1, count + 1):
            tag = "REF" if model == "F4-R" else "ALT"
            rows.append(
                {
                    "model": model,
                    "index": index,
                    "world": f"world:SYNS10{tag}{index:03d}",
                    "market_seed": randbits(128),
                    "mutation_seeds": {
                        family: {str(level): randbits(128) for level in LEVELS}
                        for family in TARGETS
                    }
                    if model == "F4-R"
                    else {},
                }
            )
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "protocol": PROTOCOL,
        "state": state,
        "population": POPULATION,
        "sessions": SESSIONS,
        "warmup": WARMUP,
        "reference": REFERENCE,
        "challenger": CHALLENGER,
        "rules": RULES,
        "levels": LEVELS,
        "targets": TARGETS,
        "assignments": rows,
    }
    with path.open("xb") as stream:
        stream.write(seal_manifest(payload))


def load_frozen(path):
    raw = path.read_bytes()
    frozen = strict_json(raw)
    claimed = frozen.pop("manifest_sha256")
    if (
        raw != seal_manifest(frozen)
        or frozen["state"] != identity()
        or frozen["protocol"] != PROTOCOL
    ):
        raise ValueError("Frozen cohort does not match the current execution source")
    dimensions = ("population", "sessions", "warmup", "reference", "challenger")
    if tuple(frozen[name] for name in dimensions) != (
        POPULATION,
        SESSIONS,
        WARMUP,
        REFERENCE,
        CHALLENGER,
    ):
        raise ValueError("Invalid frozen design dimensions")
    if canonical_json([frozen["rules"], frozen["levels"], frozen["targets"]]) != canonical_json(
        [RULES, LEVELS, TARGETS]
    ):
        raise ValueError("Frozen diagnostics differ")
    expected = [
        (model, i)
        for model, count in (("F4-R", REFERENCE), ("F6", CHALLENGER))
        for i in range(1, count + 1)
    ]
    if [(row["model"], row["index"]) for row in frozen["assignments"]] != expected:
        raise ValueError("Frozen cohort is incomplete")
    lanes = []
    for row in frozen["assignments"]:
        lanes.append(row["market_seed"])
        if row["model"] == "F4-R":
            if set(row["mutation_seeds"]) != set(TARGETS):
                raise ValueError("Missing mutation lane")
            for lane in row["mutation_seeds"].values():
                if set(lane) != {str(level) for level in LEVELS}:
                    raise ValueError("Missing mutation strength lane")
                lanes.extend(lane.values())
        elif row["mutation_seeds"]:
            raise ValueError("Challenger seed scope includes mutations")
    if (
        len(set(lanes)) != len(lanes)
        or any(type(seed) is not int or seed < 8_800_200 or seed >= 2**128 for seed in lanes)
        or len({row["world"] for row in frozen["assignments"]}) != len(expected)
    ):
        raise ValueError("Invalid or repeated evaluator-held seeds")
    return frozen, claimed


def panel(config):
    """Stream original engine blocks into an observed return-only panel."""
    engine = MarketEngine(config)
    count = config.stop_index
    values = np.empty((count, len(config.listings)))
    labels = np.empty(count, dtype=np.int8) if config.experiment.model.id == "F4-R" else None
    filled = 0
    for block in engine.blocks(64):
        start, stop = max(0, block.indices.start), block.indices.stop
        if stop > start:
            offset = start - block.indices.start
            values[start:stop] = block.log_returns[:, offset:].T
            if labels is not None:
                labels[start:stop] = block.advanced.regime[offset:]
            filled += stop - start
    if filled != count:
        raise RuntimeError("Observed return panel is incomplete")
    return values, labels


def measure(assignment, out, seal):
    start = perf_counter()
    phase = {}
    cfg = market_request(
        POPULATION,
        SESSIONS,
        WARMUP,
        assignment["market_seed"],
        assignment["world"],
        model=assignment["model"],
    )
    returns, labels = panel(cfg)
    phase["generation_s"] = perf_counter() - start
    base = diagnose(returns, labels)
    flags_by_family = []
    for family, seeds in assignment["mutation_seeds"].items():
        for level in LEVELS:
            mutation_seed = seeds[str(level)]
            measurements = diagnose(*challenge(returns, labels, family, level, mutation_seed))
            flags_by_family.append(
                {
                    "family": family,
                    "strength": level,
                    "target": TARGETS[family],
                    "measurements": measurements,
                    "flags": flags(measurements),
                }
            )
    raw = out / "observed.npz"
    with raw.open("xb") as stream:
        np.savez(
            stream,
            returns=returns,
            regimes=np.empty(0, dtype=np.int8) if labels is None else labels,
        )
    phase["total_s"] = perf_counter() - start
    return {
        "cohort_sha256": seal,
        "assignment": assignment,
        "config_sha256": cfg.config_sha256,
        "shape": list(returns.shape),
        "model": assignment["model"],
        "observed_archive_sha256": digest(raw.read_bytes()),
        "retained_raw_bytes": raw.stat().st_size,
        "phase_s": phase,
        "memory": counters(),
        "regime_support": [int(np.count_nonzero(labels == state)) for state in (0, 1)]
        if labels is not None
        else None,
        "measurements": base,
        "flags": flags(base),
        "mutations": flags_by_family,
    }


def _distribution(values):
    retained = [v for v in values if v is not None]
    count = len(retained)
    return {
        "support": count,
        "insufficient": len(values) - count,
        "mean": fmean(retained) if count else None,
        "median": median(retained) if count else None,
        "quantiles_5_95": np.quantile(retained, [0.05, 0.95]).tolist() if count else None,
        "mcse": stdev(retained) / count**0.5 if count > 1 else None,
    }


def summarize(rows):
    reference = [row for row in rows if row["model"] == "F4-R"]
    count = len(reference)
    curve = []
    for family, metric in TARGETS.items():
        for level in LEVELS:
            selected = [
                item["flags"][metric]
                for row in reference
                for item in row["mutations"]
                if item["family"] == family and item["strength"] == level
            ]
            support = sum(value is not None for value in selected)
            detected = selected.count(True)
            interval = bound(detected, support)
            verdict = "NOT_RUN" if not count else "INCONCLUSIVE"
            if count == REFERENCE and level == 1.0 and (count - support) * 10 <= count and support:
                verdict = "PASS" if detected / support >= 0.90 and interval[0] >= 0.80 else "FAIL"
            curve.append(
                {
                    "family": family,
                    "strength": level,
                    "detected": detected,
                    "support": support,
                    "insufficient": count - support,
                    "interval95": interval,
                    "rate": detected / support if support else None,
                    "status": verdict,
                }
            )
    warnings = sum(any(flag is True for flag in row["flags"].values()) for row in reference)
    interval = bound(warnings, count)
    warning_status = "NOT_RUN" if not count else "INCONCLUSIVE"
    if count == REFERENCE:
        warning_status = "PASS" if interval[1] <= 0.40 else "FAIL"
    complete = [x["status"] for x in curve if x["strength"] == 1.0] + [warning_status]
    status = (
        "FAIL"
        if "FAIL" in complete
        else "PASS"
        if all(x == "PASS" for x in complete)
        else warning_status
    )
    if status == "PASS" and "INCONCLUSIVE" in complete:
        status = "INCONCLUSIVE"
    labs = [row for row in rows if row["model"] == "F6"]
    return {
        "status": status,
        "reference_complete": count,
        "reference_planned": REFERENCE,
        "challenger_complete": len(labs),
        "challenger_planned": CHALLENGER,
        "intact_any_flag": {"flags": warnings, "interval95": interval, "status": warning_status},
        "curve": curve,
        "diagnostics": {
            model: {
                metric: _distribution([row["measurements"][metric] for row in cohort])
                for metric in RULES
            }
            for model, cohort in (("F4-R", reference), ("F6", labs))
        },
    }


def run(manifest, output, budget_seconds):
    frozen, seal = load_frozen(manifest)
    output.mkdir(parents=True, exist_ok=True)
    start = perf_counter()
    complete = []
    reason = None
    for assignment in frozen["assignments"]:
        target = output / assignment["world"].split(":")[1]
        done = target / "world.json"
        if done.exists():
            result = strict_json(done.read_bytes())
            if (
                result["cohort_sha256"] != seal
                or result["assignment"] != assignment
                or result["observed_archive_sha256"]
                != digest((target / "observed.npz").read_bytes())
            ):
                raise ValueError("Existing output belongs to a different world or has changed")
        else:
            if perf_counter() - start >= budget_seconds or shutil.disk_usage(output).free < 2**30:
                reason = "Predeclared wall-time budget or temporary disk reserve reached"
                break
            stage = Path(mkdtemp(prefix=f".{target.name}-", dir=output))
            result = measure(assignment, stage, seal)
            with (stage / done.name).open("xb") as file:
                file.write(canonical_json(result) + b"\n")
            stage.rename(target)
        complete.append(result)
        print(assignment["world"], result["phase_s"], flush=True)
    report = summarize(complete) | {
        "stop_reason": reason,
        "cohort_sha256": seal,
        "elapsed_s": perf_counter() - start,
        "platform": platform.platform(),
    }
    (output / "summary.json").write_bytes(canonical_json(report) + b"\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("freeze", "preflight", "run"))
    parser.add_argument("path", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--budget-seconds", type=int)
    args = parser.parse_args(argv)
    if args.mode == "freeze":
        freeze(args.path)
    elif args.mode == "preflight":
        args.path.mkdir()
        lane = {
            "model": "F4-R",
            "index": 1,
            "world": "world:SYNS10DEV001",
            "market_seed": 660707,
            "mutation_seeds": {
                family: {str(level): 9900100 + 4 * i + j for j, level in enumerate(LEVELS)}
                for i, family in enumerate(TARGETS)
            },
        }
        check_cfg = market_request(44, 480, 250, 660708, "world:SYNS10CHECK", model="F4-R")
        streamed, regimes = panel(check_cfg)
        complete = list(MarketEngine(check_cfg).blocks(64))
        existing = np.concatenate([block.log_returns for block in complete], axis=1).T[-480:]
        existing_labels = np.concatenate([block.advanced.regime for block in complete])[-480:]
        if not np.array_equal(existing, streamed) or not np.array_equal(existing_labels, regimes):
            raise RuntimeError("Streamed panel differs from the full original engine blocks")
        evidence = measure(lane, args.path, "development-storage-preflight")
        evidence["original_complete_blocks_equal"] = True
        (args.path / "world.json").write_bytes(canonical_json(evidence) + b"\n")
        print(evidence["phase_s"], evidence["memory"], evidence["retained_raw_bytes"])
    elif args.manifest and args.budget_seconds and args.budget_seconds > 0:
        run(args.manifest, args.path, args.budget_seconds)
    else:
        parser.error("Run requires a frozen manifest and a positive operational time budget")


if __name__ == "__main__":
    main()
