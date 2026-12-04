"""Frozen S07/S08 pilots and standard confirmation runner using the SDO market engine."""

import argparse
import json
import math
import subprocess
import sys
from bisect import bisect_left
from dataclasses import asdict
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path
from statistics import fmean, median, stdev
from time import perf_counter

import numpy as np

from sdo._contracts import canonical_json, digest
from sdo.calendar import CALENDAR_VERSION, CalendarSpec, SessionCalendar
from sdo.earnings.admission import admit_history
from sdo.earnings.model import METHOD, Mechanism, ResponsePolicy
from sdo.earnings.outcomes import measure_outcomes
from sdo.earnings.plan import ResponsePlan
from sdo.earnings.qualification import audit_contributions
from sdo.finance.economics import CompanyHistory, Economy
from sdo.identity import RunIdentity
from sdo.information.artifacts import publish_information
from sdo.information.contracts import InformationModel
from sdo.information.engine import InformationEngine
from sdo.market import MarketConfig
from sdo.market.engine import MarketEngine
from sdo.rng import SemanticKey, SemanticStream

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from technical_case import request  # noqa: E402

PROTOCOL = "sdo-04d-s07-s08-v1"
PHASES = {"pilot": (3, 72, 250, 100, 9), "confirmation": (80, 625, 1000, 500, 28)}
PRIMARY = (
    Mechanism.DISABLED,
    Mechanism.EFFICIENT,
    Mechanism.PEAD,
    Mechanism.REVERSAL,
    Mechanism.RISK,
)
FINANCE_ORIGIN = date(2018, 1, 1)


def seed(phase, world, lane):
    return int.from_bytes(
        sha256(f"{PROTOCOL}/{phase}/{world}/{lane}".encode()).digest()[:16], "big"
    )


def market_request(
    n, sessions, warmup, market_seed, world, *, mode="returns", model="F0", origin="2021-01-04"
):
    row = request(n=n, sessions=sessions, warmup=warmup, model=model, seed=market_seed)
    row["mode"], row["world_id"] = mode, world
    row["experiment"]["calendar"].update(
        origin=origin,
        range_start="2018-01-01",
        range_end="2028-12-31",
    )
    for entity in row["experiment"]["universe"]:
        if "exists_from" in entity:
            entity["exists_from"] = "2018-01-01"
    return MarketConfig.from_json(canonical_json(row))


def make_information(
    config,
    path,
    revision,
    lock,
    quarters,
    seeds,
    *,
    origin=FINANCE_ORIGIN,
    include_observations=False,
    check_resources=None,
):
    calendar = SessionCalendar(
        CalendarSpec(
            "XNYS", date(2018, 1, 2), date(2018, 1, 1), date(2028, 12, 31), CALENDAR_VERSION
        )
    )
    model = Economy(seeds["economics"], config.world_id, origin, capex_sd=0.005)
    info = InformationEngine(InformationModel(seeds["information"], config.world_id), calendar)
    for listing in config.listings:
        if check_resources is not None:
            check_resources()
        book = CompanyHistory(model, listing.issuer_id, listing.sector_id)
        book.advance(quarters)
        info.add_history(book)
    final = config.calendar().at(config.stop_index - 1)
    cutoff = final.close_utc + timedelta(minutes=30)
    info.advance(cutoff)
    key = canonical_json(
        {
            "model": model.record(),
            "information_seed": seeds["information"],
            "quarters": quarters,
            "issuers": [(row.issuer_id, row.sector_id) for row in config.listings],
            "cutoff": cutoff.isoformat(),
            "observations": include_observations,
        }
    )
    identity = RunIdentity(digest(key), revision, lock)
    path.mkdir(parents=True, exist_ok=True)
    run = publish_information(
        path, identity, info, cutoff, include_observations=include_observations
    )
    market_calendar = config.calendar()
    first = market_calendar.at(config.initial_index + 1)
    shares = {
        listing.entity_id: info.issuers[listing.issuer_id].shares.benchmark_input(listing, first)
        for listing in config.listings
        if info.issuers[listing.issuer_id].shares.available_at < first.open_utc
    }
    return run, identity, shares


def spread(rows, name):
    complete = [
        row
        for row in rows
        if row["score_status"] == "QUALIFIED" and row["windows"]["60"]["status"] == "AVAILABLE"
    ]
    complete.sort(key=lambda row: (row["observable_z"], row["event_id"]))
    count = len(complete) // 5
    if not count:
        raise RuntimeError("Insufficient complete scored events in a world")
    top = fmean(row["windows"]["60"][name] for row in complete[-count:])
    bottom = fmean(row["windows"]["60"][name] for row in complete[:count])
    return 100 * (top - bottom), tuple(row["event_id"] for row in complete)


def acf(panel):
    centered = panel - panel.mean(axis=1, keepdims=True)
    return float(
        np.median(np.sum(centered[:, :-1] * centered[:, 1:], axis=1) / np.sum(centered**2, axis=1))
    )


class _AuditedRiskMarket(MarketEngine):
    """Audit each generated risk block before the outcome reducer consumes it."""

    def __init__(self, config, *, response):
        super().__init__(config, response=response)
        self._event_receipts = sorted(
            response.receipts(self.next_index, config.stop_index), key=lambda row: row["index"]
        )
        self._event_starts = [row["index"] for row in self._event_receipts]
        self.checked_risk_rows = 0

    def advance(self, count):
        block = super().advance(count)
        first, stop = block.indices.start, block.indices.stop
        begin = bisect_left(self._event_starts, first - 60)
        end = bisect_left(self._event_starts, stop)
        # The risk treatment prices original information efficiently, so only day zero has own mass.
        receipts = (
            row
            | {
                "applied_lag_start": max(0, first - row["index"]),
                "applied_lag_stop": min(61, stop - row["index"]),
                "applied_own": row["original_information"] if row["index"] >= first else 0.0,
                "pending_own": 0.0,
            }
            for row in self._event_receipts[begin:end]
        )
        draws = {}
        for index in block.indices:
            day = self.calendar.at(index).date.isoformat()
            key = SemanticKey(
                self.response.policy.seed, f"{METHOD}:{self.config.world_id}", "risk", "market", day
            )
            draws[index] = float(SemanticStream(key).generator.normal(0.0008, 0.008))
        evidence = audit_contributions(
            receipts,
            (asdict(row) for day in block.earnings for row in day),
            first,
            stop,
            mode="risk",
            risk_draws=draws,
        )
        self.checked_risk_rows += evidence["checked_risk_rows"]
        return block


def world(phase, index, root, revision, lock, *, capture=None, check_resources=None):
    started = perf_counter()
    _, n, sessions, warmup, quarters = PHASES[phase]
    seeds = {
        name: seed(phase, index, name)
        for name in ("economics", "information", "market", "response")
    }
    name = f"world:SYNEARN{phase[0].upper()}{index:03d}"
    # Pilot markets begin in the first quarter after three years of economic warm-up.
    if phase == "pilot":
        finance_origin = date(2020, 1, 1)
    else:
        finance_origin = FINANCE_ORIGIN
    config = market_request(n, sessions, warmup, seeds["market"], name)
    # Pilot warm-up starts before the first public cash figures, which is explicitly allowed.
    path, identity, _ = make_information(
        config,
        root,
        revision,
        lock,
        quarters,
        seeds,
        origin=finance_origin,
        check_resources=check_resources,
    )
    seal_time = perf_counter()
    admission = admit_history(path, expected_identity=identity)
    admitted = perf_counter()
    pair = {}
    common_background, common_events = None, None
    scopes = {}
    for mode in PRIMARY:
        if check_resources is not None:
            check_resources()
        plan = ResponsePlan(config, admission, ResponsePolicy(seeds["response"], mode))
        engine = _AuditedRiskMarket if mode == Mechanism.RISK else MarketEngine
        market = engine(config, response=plan)
        records, returns, background = measure_outcomes(plan, market)
        if common_background is not None and not np.array_equal(common_background, background):
            raise RuntimeError("Background innovations changed across treatments")
        common_background = background
        if capture is not None:
            capture(mode, records, returns, background)
        if mode == Mechanism.DISABLED:
            pair[mode.value] = {"raw_lag1_acf_world_median": acf(returns[:, warmup - 1 :])}
            continue
        raw, ids = spread(records, "observed_log_return")
        oracle, oracle_ids = spread(records, "oracle_excluding_risk")
        if ids != oracle_ids or common_events is not None and ids != common_events:
            raise RuntimeError("Treatment changed observable member ranking")
        common_events = ids
        pair[mode.value] = {"post60_log_pp": raw, "oracle_post60_log_pp": oracle}
        scopes[mode.value] = {
            "events_in_window": len(records),
            "complete_score_rank": len(ids),
            "missing": sum(row["score_status"] != "QUALIFIED" for row in records),
            "censored": sum(row["windows"]["60"]["status"] != "AVAILABLE" for row in records),
            "overlap": sum(row["later_or_same_session_own_event_within_60"] for row in records),
        }
        if mode == Mechanism.RISK:
            scopes[mode.value]["independently_checked_risk_rows"] = market.checked_risk_rows
    return {
        "protocol": PROTOCOL,
        "phase": phase,
        "index": index,
        "world": name,
        "seeds": seeds,
        "candidate": revision,
        "dependency_lock": lock,
        "issuers": n,
        "warmup": warmup,
        "observed_sessions": sessions,
        "quarters": quarters,
        "history_run_id": identity.run_id,
        "information_seconds": seal_time - started,
        "admission_seconds": admitted - seal_time,
        "seconds": perf_counter() - started,
        "estimates": pair,
        "coverage": scopes,
    }


def summarize(rows, phase):
    from scipy.stats import t

    estimates = {}
    transforms = {
        "f0_acf": lambda s: s["disabled"]["raw_lag1_acf_world_median"],
        "efficient_post60": lambda s: s["efficient"]["post60_log_pp"],
        "pead_paired": lambda s: s["pead"]["post60_log_pp"] - s["efficient"]["post60_log_pp"],
        "reversal_paired": lambda s: (
            s["reversal"]["post60_log_pp"] - s["efficient"]["post60_log_pp"]
        ),
        "risk_oracle_paired": lambda s: (
            s["risk"]["oracle_post60_log_pp"] - s["efficient"]["post60_log_pp"]
        ),
    }
    n = len(rows)
    confirm = phase == "confirmation" and n == PHASES["confirmation"][0]
    directional = {}
    for name, estimate in transforms.items():
        values = [estimate(row["estimates"]) for row in rows]
        center = fmean(values)
        margin = 0.03 if name == "f0_acf" else 0.50
        result = {"mean": center, "median": median(values), "range": [min(values), max(values)]}
        if phase == "confirmation":
            result["quantiles_5_95"] = np.quantile(values, [0.05, 0.95]).tolist()
        if n >= 2:
            se = stdev(values) / math.sqrt(n)
            error = t.ppf(0.95, n - 1) * se
            result.update(mcse=se, interval90=[center - error, center + error])
            if se != 0:
                if name in {"pead_paired", "reversal_paired"}:
                    direction = 1 if name == "pead_paired" else -1
                    directional[name] = float(t.sf((direction * center - margin) / se, n - 1))
                else:
                    result["tost_p"] = float(
                        max(
                            t.sf((center + margin) / se, n - 1),
                            t.cdf((center - margin) / se, n - 1),
                        )
                    )
            elif name in {"pead_paired", "reversal_paired"}:
                direction = 1 if name == "pead_paired" else -1
                directional[name] = 0.0 if direction * center > margin else 1.0
            else:
                result["tost_p"] = 0.0 if abs(center) < margin else 1.0
        estimates[name] = result
    running = 0.0
    for i, (name, pvalue) in enumerate(sorted(directional.items(), key=lambda row: row[1])):
        running = max(running, min(1.0, (len(directional) - i) * pvalue))
        estimates[name].update(one_sided_p=pvalue, holm_p=running)
    for name, values in estimates.items():
        pvalue = values.get("holm_p", values.get("tost_p", 1.0))
        values["verdict"] = ("PASS" if pvalue <= 0.05 else "INCONCLUSIVE") if confirm else "NOT_RUN"
    return {"phase": phase, "worlds": n, "confirmatory_worlds_required": 80, "estimands": estimates}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=PHASES)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    root = args.directory
    root.mkdir(parents=True, exist_ok=True)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    lock = sha256(Path("uv.lock").read_bytes()).hexdigest()
    results = []
    with (root / "worlds.jsonl").open("x", encoding="utf-8") as stream:
        for i in range(1, PHASES[args.phase][0] + 1):
            result = world(args.phase, i, root / f"world-{i:03d}", revision, lock)
            stream.write(json.dumps(result, sort_keys=True) + "\n")
            stream.flush()
            results.append(result)
            print(args.phase, i, f"{result['seconds']:.2f}", flush=True)
    (root / "summary.json").write_bytes(canonical_json(summarize(results, args.phase)) + b"\n")


if __name__ == "__main__":
    main()
