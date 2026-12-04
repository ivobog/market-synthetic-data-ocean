"""One scoped native Windows cold run and one paired run sharing admitted history."""

import argparse
import json
import platform
import subprocess
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from benchmark_company_finance import peak_memory
from s07_s08_response import market_request

from sdo._contracts import canonical_json, digest
from sdo.calendar import CALENDAR_VERSION, CalendarSpec, SessionCalendar
from sdo.core import EARNINGS, EARNINGS_EVENTS, generate, verify_run
from sdo.earnings.admission import admit_history
from sdo.earnings.model import Mechanism, ResponsePolicy
from sdo.earnings.plan import ResponsePlan
from sdo.earnings.qualification import audit_contributions
from sdo.finance.economics import Economy
from sdo.finance.history import CompanyInput, HistoryRequest, publish_histories
from sdo.identity import RunIdentity
from sdo.information.artifacts import publish_information
from sdo.information.contracts import InformationModel
from sdo.information.engine import InformationEngine
from sdo.public_data import json_rows
from sdo.qualification import check_portfolios, check_technical
from sdo.technical import Catalogue


def workload(
    root, *, issuers=625, sessions=30, warmup=274, quarters=12, paired=True, validate=True
):
    start = perf_counter()
    revision, tree = subprocess.check_output(
        ["git", "rev-parse", "HEAD", "HEAD^{tree}"], text=True
    ).splitlines()
    lock = sha256(Path("uv.lock").read_bytes()).hexdigest()
    root.mkdir(exist_ok=True, parents=True)
    modes = (Mechanism.EFFICIENT, Mechanism.PEAD) if paired else (Mechanism.EFFICIENT,)
    for part in ("finance", "information", *(mode.value for mode in modes)):
        (root / part).mkdir()
    seed = 503804
    config = market_request(
        issuers, sessions, warmup, seed, "world:SYNEARNBENCH", mode="bars", origin="2023-11-22"
    )
    calendar = SessionCalendar(
        CalendarSpec(
            "XNYS", date(2020, 1, 2), date(2019, 1, 1), date(2025, 12, 31), CALENDAR_VERSION
        )
    )
    source_model = Economy(seed + 1, config.world_id, date(2021, 1, 1), capex_sd=0.005)
    info_model = InformationModel(seed + 2, config.world_id)
    information = InformationEngine(info_model, calendar)
    request = HistoryRequest(
        source_model,
        tuple(CompanyInput(listing.issuer_id, listing.sector_id) for listing in config.listings),
        quarters,
    )
    times = {}
    stamp = perf_counter()
    history = publish_histories(
        root / "finance", request, revision, lock, observe=information.add_history
    )
    times["financial_history_generation_and_registration_s"] = perf_counter() - stamp
    cal = config.calendar()
    final = cal.at(config.stop_index - 1)
    cutoff = final.close_utc + timedelta(minutes=30)
    oldest = cal.at(config.initial_index + 1)
    bridge = {
        listing.entity_id: information.issuers[listing.issuer_id].shares.benchmark_input(
            listing, oldest
        )
        for listing in config.listings
    }
    stamp = perf_counter()
    information.advance(cutoff)
    times["information_queue_s"] = perf_counter() - stamp
    identity = RunIdentity(
        digest(
            canonical_json(
                {
                    "history": request.identity(revision, lock).run_id,
                    "information": info_model.seed,
                    "cutoff": cutoff.isoformat(),
                    "scope": "04d-without-treated-valuation-v1",
                }
            )
        ),
        revision,
        lock,
    )
    stamp = perf_counter()
    info_path = publish_information(root / "information", identity, information, cutoff)
    times["information_publication_s"] = perf_counter() - stamp
    del information
    stamp = perf_counter()
    history_admitted = admit_history(info_path, expected_identity=identity)
    times["event_admission_s"] = perf_counter() - stamp
    catalogue = Catalogue.load(Path("contracts"))

    products = {}
    for mode in modes:
        stamp = perf_counter()
        plan = ResponsePlan(config, history_admitted, ResponsePolicy(seed + 3, mode))
        phases = {"response_planning_s": perf_counter() - stamp}
        market_started = perf_counter()
        run = generate(
            config,
            root / mode.value,
            catalogue,
            response=plan,
            shares=bridge,
            revision=revision,
            lock=lock,
            history="observed",
            timings=phases,
        )
        phases["market_treatment_generation_s"] = perf_counter() - market_started
        row = {
            "run": run.name,
            "timings": phases,
            "elapsed_s": perf_counter() - stamp,
            "process_peak_working_set_mib": peak_memory(),
            "bytes": sum(p.stat().st_size for p in run.rglob("*") if p.is_file()),
        }
        if mode == Mechanism.EFFICIENT:
            row["cold_integrated_s"] = perf_counter() - start
        products[mode.value] = row
        if not validate:
            continue
        validation = perf_counter()
        verify_run(run, catalogue)
        oracle = audit_contributions(
            json_rows(run / EARNINGS_EVENTS),
            json_rows(run / EARNINGS),
            config.initial_index + 1,
            config.stop_index,
            mode=mode.value,
        )
        row["validation"] = oracle | check_portfolios(run) | check_technical(run)
        row["independent_validation_s"] = perf_counter() - validation
        access = perf_counter()
        count = sum(1 for bar in json_rows(run / "public/native/market_bars.jsonl"))
        row["observations_readback"] = {"bars": count, "seconds": perf_counter() - access}
    return {
        "candidate": revision,
        "tree": tree,
        "lock": lock,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "issuers": issuers,
        "observed_sessions": sessions,
        "financial_quarters": quarters,
        "warmup_calendar_sessions": warmup,
        "complete_warmup_bars": warmup - 1,
        "timings": times,
        "treatments": products,
        "seeds": [seed, seed + 1, seed + 2, seed + 3],
        "financial_run": history.name,
        "information_run": info_path.name,
        "information_public_bytes": sum(
            p.stat().st_size for p in (info_path / "public").rglob("*") if p.is_file()
        ),
        "full_worker_peak_working_set_mib": peak_memory(),
        "scope": "Cold native integrated generation with optional shared-history paired market",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    report = workload(args.output)
    (args.output / "measurement.json").write_bytes(canonical_json(report) + b"\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
