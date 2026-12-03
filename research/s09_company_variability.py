"""Prespecified S09 actual-only variability trial using the installed SDO model."""

import argparse
import json
import math
import subprocess
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from statistics import mean, median, stdev
from time import perf_counter

from sdo.finance.economics import CompanyHistory, Economy
from sdo.finance.history import CompanyInput, history_records
from sdo.finance.ledger import FINANCING, JOURNAL
from sdo.finance.observations import GROWTH, DisclosedQuarter, DistressNotice, compile_financial
from sdo.finance.qualification import audit_history, audit_observations

POPULATION = 625
QUARTERS = 12
ORIGIN = date(2020, 1, 1)
SECTORS = ("XLK", "XLE", "XLV", "XLI", "XLY", "XLP", "XLC", "XLB", "XLU")
PROTOCOL = "sdo-04b-s09-actual-v1"
TRIALS = {"pilot": 3, "confirmation": 80}
CUTOFF = datetime(2023, 2, 15, tzinfo=UTC)


def seed_for(phase, index):
    key = f"{PROTOCOL}/{phase}/{index:03d}"
    return int.from_bytes(sha256(key.encode()).digest()[:16], "big")


def inputs(population=POPULATION):
    return (
        CompanyInput(f"issuer:SYN{i + 1:06d}", f"sector:{SECTORS[i % len(SECTORS)]}")
        for i in range(population)
    )


def disclosure_fixture(history):
    """Inject explicit 35-day availability with no publication scheduler."""
    posted = defaultdict(list)
    for table, row in history.ledger.records():
        if table == JOURNAL:
            posted[row["period"]].append(row)
    for outcome in history.results:
        if outcome.statement_bytes is not None:
            when = datetime.combine(
                outcome.period.end + timedelta(days=35), datetime.min.time(), UTC
            )
            yield DisclosedQuarter.bind(
                outcome.statement,
                posted[outcome.period.id],
                when,
                f"fixture:report:{outcome.period.id}",
            )


def study_observations(history, cutoff=CUTOFF, *, audit=False):
    """Admit historical reports and the separately timed terminal notice for S09."""
    world, issuer = history.config.world, history.issuer
    reports = tuple(disclosure_fixture(history))
    terminal = next((row for row in history.results if row.status == "DISTRESSED"), None)
    notice = None
    if terminal is not None:
        at = terminal.distress_at
        notice = DistressNotice(
            world, issuer, at, at + timedelta(days=35), f"fixture:distress:{terminal.period.id}"
        )
    rows = compile_financial(world, issuer, cutoff, reports, distress=notice)
    if audit or notice is not None:
        audit_observations(rows, reports, cutoff, distress=notice)
    return rows


def exact(row):
    return Fraction(*row["exact_ratio"]) if row["value"] is not None else None


def distribution(values):
    if not values:
        return {"n": 0}
    ordered = sorted(values)

    def pick(p):
        return ordered[min(len(ordered) - 1, int(p * len(ordered)))]

    return dict(
        n=len(values),
        min=ordered[0],
        p10=pick(0.10),
        median=median(ordered),
        p90=pick(0.90),
        max=ordered[-1],
        mean=mean(ordered),
    )


def world(phase, index):
    started = perf_counter()
    seed = seed_for(phase, index)
    model = Economy(seed, f"world:SYNS09{phase[0].upper()}{index:03}", ORIGIN, capex_sd=0.005)
    counts = Counter()
    distributions = defaultdict(list)
    unexplained = []
    for i, item in enumerate(inputs()):
        history = CompanyHistory(model, item.issuer, item.sector)
        history.advance(QUARTERS)
        rows = study_observations(history, CUTOFF, audit=i < 5)
        rates = [rows[f"{name}_growth_ttm_yoy"] for name in GROWTH]
        for name, record in zip(GROWTH, rates, strict=True):
            counts[f"{name}:{record['reason_code']}"] += 1
            if record["value"] is not None:
                distributions[name].append(record["value"])
        if all(row["value"] is not None for row in rates):
            counts["four_comparable"] += 1
            distinct = {exact(row) for row in rates}
            if len(distinct) == 1:
                counts["all_four_identical"] += 1
                unexplained.append(
                    {"issuer_id": item.issuer, "rates": [row["exact_ratio"] for row in rates]}
                )
        revenue, cash_flow = exact(rates[0]), exact(rates[-1])
        if revenue is not None and cash_flow is not None:
            counts["revenue_fcf_comparable"] += 1
            counts["revenue_fcf_distinct"] += revenue != cash_flow
            counts["revenue_fcf_opposite"] += revenue * cash_flow < 0

        previous_margin = None
        for result in history.results:
            counts[result.status.lower()] += 1
            statement = result.statement
            if statement is None:
                continue
            income, cash, balance = (statement[key] for key in ("income", "cash_flow", "balance"))
            counts["positive_ni_negative_cfo"] += income["net_income"] > 0 and cash["cfo"] < 0
            counts["positive_ni_negative_fcf"] += income["net_income"] > 0 and cash["fcf"] < 0
            counts["negative_equity"] += balance["equity"] < 0
            margin = Fraction(income["ebit"], income["revenue"])
            if previous_margin is not None:
                change = margin - previous_margin
                counts["margin_up"] += change > 0
                counts["margin_down"] += change < 0
                counts["margin_flat"] += change == 0
                distributions["margin_change"].append(float(change))
            previous_margin = margin
        for table, row in history.ledger.records():
            if table == FINANCING and row["type"] == "PAYMENT":
                counts["draws"] += row["draw"] > 0
                counts["draw_native_amount"] += row["draw"]
                counts["declines"] += len(row["declined"])
        if i < 5:
            audit_history(tuple(history_records(history)), item)
            counts["independently_checked_issuers"] += 1

    assert sum(counts[key] for key in ("closed", "distressed", "censored")) == POPULATION * QUARTERS
    return {
        "schema": PROTOCOL,
        "phase": phase,
        "world": index,
        "seed": seed,
        "model": model.record(),
        "issuer_count": POPULATION,
        "quarter_count": QUARTERS,
        "counts": dict(counts),
        "distributions": {name: distribution(series) for name, series in distributions.items()},
        "unexplained_ties": unexplained,
        "seconds": perf_counter() - started,
    }


def summarize(rows):
    metrics = {}
    for key in sorted(set().union(*(row["counts"] for row in rows))):
        values = [row["counts"].get(key, 0) for row in rows]
        summary = distribution(values)
        if len(values) >= 2:
            summary["mcse"] = stdev(values) / math.sqrt(len(values))
        metrics[key] = summary
    growth = {}
    for key in (*GROWTH, "margin_change"):
        values = [
            row["distributions"][key]["median"]
            for row in rows
            if row["distributions"].get(key, {}).get("n")
        ]
        growth[key] = distribution(values)
        if len(values) >= 2:
            growth[key]["mcse_of_world_medians"] = stdev(values) / math.sqrt(len(values))

    confirmation = [row for row in rows if row["phase"] == "confirmation"]
    complete = len(confirmation) == TRIALS["confirmation"]
    qualified = complete and all(
        not row["unexplained_ties"]
        and row["counts"].get("four_comparable", 0) > 0
        and row["counts"].get("margin_up", 0) > 0
        and row["counts"].get("margin_down", 0) > 0
        and all(
            row["distributions"].get(key, {}).get("min")
            != row["distributions"].get(key, {}).get("max")
            for key in GROWTH
        )
        for row in confirmation
    )
    return {
        "phase": rows[0]["phase"],
        "worlds": len(rows),
        "required_confirmatory_worlds": 80,
        "actual_only_verdict": ("PASS" if qualified else "FAIL") if complete else "INCOMPLETE",
        "analyst_expected_margin": "NOT_RUN",
        "counts_across_worlds": metrics,
        "distribution_of_world_medians": growth,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=TRIALS)
    parser.add_argument("output", type=Path)
    parser.add_argument("--through", type=int, help="Stop at this world and leave study incomplete")
    args = parser.parse_args()
    dest = args.output
    dest.mkdir(parents=True, exist_ok=True)
    raw = dest / "worlds.jsonl"
    summary = dest / "summary.json"
    requested = TRIALS[args.phase] if args.through is None else args.through
    if not 1 <= requested <= TRIALS[args.phase]:
        parser.error("Invalid frozen study index")
    prior = [json.loads(line) for line in raw.read_text().splitlines()] if raw.exists() else []
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if any(
        row["candidate"] != head or row["phase"] != args.phase or row["world"] != i
        for i, row in enumerate(prior, 1)
    ):
        raise RuntimeError("Refusing to mix study provenance")
    with raw.open("a", encoding="utf8") as handle:
        for i in range(len(prior) + 1, requested + 1):
            result = world(args.phase, i) | {"candidate": head}
            prior.append(result)
            handle.write(json.dumps(result, sort_keys=True) + "\n")
            handle.flush()
            summary.write_text(json.dumps(summarize(prior), indent=2) + "\n", encoding="utf8")
            print(args.phase, i, round(result["seconds"], 2), flush=True)


if __name__ == "__main__":
    main()
