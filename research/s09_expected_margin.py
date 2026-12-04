"""Frozen expected-margin S09 study using the actual SDO information queue."""

import argparse
import json
import math
import subprocess
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, date, datetime
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from statistics import fmean, median, stdev
from time import perf_counter

from sdo.calendar import CALENDAR_VERSION, CalendarSpec, SessionCalendar
from sdo.finance.economics import CompanyHistory, Economy
from sdo.information.contracts import InformationModel
from sdo.information.engine import InformationEngine
from sdo.information.observations import expected
from sdo.information.qualification import audit_expected, audit_tape

PROTOCOL = "sdo-04c-s09-expected-v1"
ORIGIN = date(2020, 1, 1)
CUTOFF = datetime(2021, 9, 20, 23, tzinfo=UTC)
POPULATION = 625
QUARTERS = 6
PHASES = {"pilot": 3, "confirmation": 80}
SECTORS = ("XLK", "XLE", "XLV", "XLI", "XLY", "XLP", "XLC", "XLB", "XLU")


def seed_for(phase, index, component):
    data = f"{PROTOCOL}/{phase}/{index}/{component}".encode()
    return int.from_bytes(sha256(data).digest()[:16], "big")


@lru_cache(maxsize=1)
def calendar():
    return SessionCalendar(
        CalendarSpec(
            "XNYS", date(2020, 1, 2), date(2019, 1, 1), date(2023, 12, 31), CALENDAR_VERSION
        )
    )


def issuer(index):
    return f"issuer:SYN{index + 1:06d}", "sector:" + SECTORS[index % len(SECTORS)]


def describe(series):
    if not series:
        return {"n": 0}
    values = sorted(series)
    return {
        "n": len(values),
        "min": values[0],
        "p10": values[int(0.10 * len(values))],
        "median": median(values),
        "p90": values[int(0.90 * len(values))],
        "max": values[-1],
        "mean": fmean(values),
    }


def examine(rows, counts, numbers):
    grouped = defaultdict(dict)
    actual = {}
    early, late = defaultdict(list), defaultdict(list)
    for row in rows:
        kind = row["kind"]
        counts["published:" + kind] += 1
        if kind == "surprise":
            grouped[row["release_ref"]][row["signal_kind"], row["metric"]] = row
            counts["surprise:" + row["denominator_status"]] += 1
            counts["loss_crossing"] += row["loss_crossing"]
        if kind == "report":
            actual[row["target"]] = row
        if kind == "forecast" and row["vintage"] in ("early", "late"):
            (early if row["vintage"] == "early" else late)[row["target"]].append(row)
        if kind == "consensus" and row["metric"] == "basic_eps":
            numbers["analyst_coverage"].append(row["analyst_count"])
            if row["dispersion"] is not None:
                numbers["analyst_dispersion"].append(row["dispersion"])
    for value in grouped.values():
        rev = value.get(("ACTUAL", "revenue"), {}).get("raw")
        eps = value.get(("ACTUAL", "basic_eps"), {}).get("raw")
        guidance = value.get(("GUIDANCE", "basic_eps"), {}).get("raw")
        if rev is not None and eps is not None:
            counts["comparable_surprise_signs"] += 1
            counts["revenue_eps_disagreement"] += rev * eps < 0
        if eps is not None and guidance is not None:
            counts["comparable_actual_guidance"] += 1
            counts["eps_beat_lower_guidance"] += eps > 0 > guidance
            counts["eps_miss_higher_guidance"] += eps < 0 < guidance
    for target, record in actual.items():
        a, b = early.get(target, ()), late.get(target, ())
        realized = record["basic_eps"]
        public = record["public_at"]
        for stage, entries in (("early", a), ("late", b)):
            errors = [r["basic_eps"] - realized for r in entries if r["public_at"] < public]
            numbers[f"{stage}_analyst_signed_eps_error"].extend(errors)
            numbers[f"{stage}_analyst_absolute_eps_error"].extend(abs(x) for x in errors)
        if a and b:
            p = {x["analyst_id"]: x["basic_eps"] for x in a if x["public_at"] < public}
            q = {x["analyst_id"]: x["basic_eps"] for x in b if x["public_at"] < public}
            for name in p.keys() & q.keys():
                delta = abs(q[name] - realized) - abs(p[name] - realized)
                numbers["matched_late_minus_early_absolute_error"].append(delta)
                counts["matched_early_late"] += 1


def world(phase, index, population=POPULATION):
    start = perf_counter()
    world_id = f"world:SYNEXP{phase[0].upper()}{index:03d}"
    economic_seed = seed_for(phase, index, "economics")
    information_seed = seed_for(phase, index, "information")
    economic = Economy(economic_seed, world_id, ORIGIN, capex_sd=0.005)
    information = InformationModel(information_seed, world_id)
    counts, numbers = Counter(), defaultdict(list)
    for i in range(population):
        name, sector = issuer(i)
        company = CompanyHistory(economic, name, sector)
        company.advance(QUARTERS)
        engine = InformationEngine(information, calendar())
        engine.add_history(company)
        engine.advance(CUTOFF)
        ratios, blocks = expected(engine, name, CUTOFF)
        published = engine.public_rows(CUTOFF, name)
        row = ratios["fy1_expected_margin_change"]
        counts["expected_margin:" + row["reason"]] += 1
        if row["value"] is not None:
            numbers["expected_margin_change"].append(row["value"])
            numbers["expected_margin"].append(ratios["fy1_expected_margin"]["value"])
            counts["margin_improved"] += row["value"] > 0
            counts["margin_deteriorated"] += row["value"] < 0
            counts["margin_tied"] += row["value"] == 0
        examine(published, counts, numbers)
        counts.update(x.status.lower() for x in company.results)
        counts["terminal_issuers"] += company.ledger.distressed
        if i < 2:
            audit_tape(published, calendar())
            audit_expected(blocks, ratios, published, CUTOFF)
            counts["independently_checked_issuers"] += 1
    if sum(counts[k] for k in ("closed", "distressed", "censored")) != population * QUARTERS:
        raise RuntimeError("Study population incomplete")
    return {
        "protocol": PROTOCOL,
        "phase": phase,
        "world": index,
        "world_id": world_id,
        "economic_seed": economic_seed,
        "information_seed": information_seed,
        "issuers": population,
        "quarters": QUARTERS,
        "cutoff": CUTOFF.isoformat(),
        "counts": dict(counts),
        "distributions": {k: describe(v) for k, v in numbers.items()},
        "seconds": perf_counter() - start,
    }


def summarize(rows):
    names = set().union(*(row["counts"] for row in rows))
    counts, summaries = {}, {}
    for name in sorted(names):
        values = [row["counts"].get(name, 0) for row in rows]
        stats = describe(values) | {"total": sum(values)}
        if len(values) > 1:
            stats["mcse"] = stdev(values) / math.sqrt(len(values))
        counts[name] = stats
    metrics = set().union(*(row["distributions"] for row in rows))
    for name in sorted(metrics):
        values = [
            row["distributions"][name]["median"]
            for row in rows
            if row["distributions"].get(name, {}).get("n")
        ]
        stats = describe(values)
        if len(values) > 1:
            stats["mcse_of_world_medians"] = stdev(values) / math.sqrt(len(values))
        summaries[name] = stats
    completed = rows[0]["phase"] == "confirmation" and len(rows) == PHASES["confirmation"]
    qualified = completed and all(
        row["issuers"] == POPULATION
        and row["counts"].get("margin_improved", 0) > 0
        and row["counts"].get("margin_deteriorated", 0) > 0
        and row["distributions"]["expected_margin"]["min"]
        < row["distributions"]["expected_margin"]["max"]
        for row in rows
    )
    return {
        "protocol": PROTOCOL,
        "phase": rows[0]["phase"],
        "worlds": len(rows),
        "required_confirmatory_worlds": PHASES["confirmation"],
        "expected_margin_verdict": ("PASS" if qualified else "FAIL") if completed else "INCOMPLETE",
        "counts_across_worlds": counts,
        "distribution_of_world_medians": summaries,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=PHASES)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=1)
    parser.add_argument("--through", type=int)
    args = parser.parse_args()
    through = args.through or PHASES[args.phase]
    if not 1 <= through <= PHASES[args.phase]:
        parser.error("World index outside frozen phase plan")
    args.output.mkdir(parents=True, exist_ok=True)
    result, summary = (args.output / name for name in ("worlds.jsonl", "summary.json"))
    prior = (
        [json.loads(line) for line in result.read_bytes().splitlines()] if result.exists() else []
    )
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if any(
        (r["phase"], r["world"], r["candidate"]) != (args.phase, i, head)
        for i, r in enumerate(prior, 1)
    ):
        raise RuntimeError("Refusing to mix study provenance")
    first = len(prior) + 1
    with (
        ProcessPoolExecutor(max_workers=args.workers) as pool,
        result.open("a", encoding="utf8") as f,
    ):
        jobs = {
            i: pool.submit(world, args.phase, i)
            for i in range(first, min(first + args.workers, through + 1))
        }
        for i in range(first, through + 1):
            row = jobs.pop(i).result() | {"candidate": head}
            following = i + args.workers
            if following <= through:
                jobs[following] = pool.submit(world, args.phase, following)
            prior.append(row)
            f.write(json.dumps(row, sort_keys=True) + "\n")
            f.flush()
            temp = summary.with_suffix(".tmp")
            temp.write_text(json.dumps(summarize(prior), indent=2) + "\n", encoding="utf8")
            temp.replace(summary)
            print(args.phase, i, f"{row['seconds']:.2f}", flush=True)


if __name__ == "__main__":
    main()
