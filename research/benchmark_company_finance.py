"""Fresh Windows finance and scoped market-plus-finance benchmark processes."""

import argparse
import ctypes
import json
import os
import platform
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from functools import wraps
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from s09_company_variability import ORIGIN, inputs

from sdo._contracts import canonical_json, digest
from sdo.artifacts import StreamPublication
from sdo.core import generate, verify_run
from sdo.finance import economics
from sdo.finance import history as history_module
from sdo.finance.artifacts import _companies
from sdo.finance.economics import Economy, moment, scaled_opening
from sdo.finance.history import (
    CompanyInput,
    HistoryRequest,
    iter_history_records,
    publish_histories,
)
from sdo.finance.ledger import JOURNAL, STATEMENT
from sdo.finance.model import FiscalQuarter
from sdo.finance.observations import (
    ClosingQuote,
    DisclosedQuarter,
    DistressNotice,
    KnownShares,
    compile_financial,
)
from sdo.finance.qualification import audit_history, audit_observations
from sdo.identity import RunIdentity
from sdo.public_data import json_rows
from sdo.qualification import check_portfolios
from sdo.technical import Catalogue
from sdo.technical.inputs import parse_stamp

OBS = "truth/company/financial_observations.jsonl"
MATRIX = [("finance", 100, 4, 1), ("finance", 625, 12, 1), ("finance", 625, 24, 1)]
MATRIX += [("integrated", 625, 12, trial) for trial in range(1, 6)]


def peak_memory():
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (label, ctypes.c_size_t)
            for label in (
                "peak",
                "working",
                "quota_peak_paged",
                "quota_paged",
                "quota_peak_nonpaged",
                "quota_nonpaged",
                "pagefile",
                "peak_pagefile",
            )
        ]

    state = Counters()
    state.size = ctypes.sizeof(state)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    psapi.GetProcessMemoryInfo.argtypes = (
        wintypes.HANDLE,
        ctypes.POINTER(Counters),
        wintypes.DWORD,
    )
    if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(state), state.size):
        raise ctypes.WinError(ctypes.get_last_error())
    return state.peak / 2**20


def profiler():
    steps = Counter()

    def measure(label, operation):
        @wraps(operation)
        def measured(*args, **kwargs):
            start = perf_counter()
            try:
                return operation(*args, **kwargs)
            finally:
                steps[label] += perf_counter() - start

        return measured

    economics.quarterly_innovation = measure("innovation_s", economics.quarterly_innovation)
    cls = economics.CompanyHistory
    cls.plan = measure("planning_s", cls.plan)
    cls.settle = measure("settlement_s", cls.settle)
    history_module.canonical_json = measure(
        "history_serialization_s", history_module.canonical_json
    )
    original_append = StreamPublication.append
    measured_append = measure("history_serialization_s", original_append)

    def append(publication, path, payload):
        if path != OBS and path.startswith(("truth/company/", "truth/finance/")):
            return measured_append(publication, path, payload)
        return original_append(publication, path, payload)

    StreamPublication.append = append
    return steps, measure


def observable_inputs(records, world, issuer):
    journal = defaultdict(list)
    statements = []
    distress = None
    for table, row in records:
        if table == JOURNAL:
            journal[row["period"]].append(row)
        elif table == STATEMENT:
            statements.append(row)
        elif table == "truth/company/quarter.jsonl" and row["status"] == "DISTRESSED":
            at = parse_stamp(row["distress_at"])
            distress = DistressNotice(
                world, issuer, at, at + timedelta(days=35), f"fixture:distress:{row['period']}"
            )
    reports = []
    for row in statements:
        when = datetime.fromisoformat(row["period_end_exclusive"]).replace(tzinfo=UTC)
        period = row["period"]
        reports.append(
            DisclosedQuarter.bind(
                row, journal[period], when + timedelta(days=35), f"fixture:report:{period}"
            )
        )
    return tuple(reports), distress


def native_snapshot(root, request, history_path, identity, cutoff, quotes, shares, timed):
    binding = {
        "history_run_id": identity.run_id,
        "cutoff": cutoff.isoformat(),
        "availability": "benchmark-explicit-35-calendar-days-v1",
        "price_sources": [row.source_ref for row in quotes.values()],
        "shares_sources": [row.source_ref for row in shares.values()],
    }
    snapshot = RunIdentity(
        digest(canonical_json(binding)),
        identity.generator_revision,
        identity.dependency_lock_sha256,
    )
    compile_rows = timed("aggregation_s", compile_financial)
    encode = timed("observation_serialization_s", canonical_json)
    with StreamPublication(root, snapshot) as publisher:
        emit = timed("observation_serialization_s", publisher.append)
        for (_, issuer), records in iter_history_records(
            history_path, request, identity.generator_revision, identity.dependency_lock_sha256
        ):
            reports, notice = observable_inputs(records, request.model.world, issuer)
            rows = compile_rows(
                request.model.world,
                issuer,
                cutoff,
                reports,
                quote=quotes.get(issuer),
                shares=(shares[issuer],) if issuer in shares else (),
                distress=notice,
            )
            for field in sorted(rows):
                emit(OBS, encode(rows[field]) + b"\n")
        return publisher.publish()


def market_inputs(request, root, identity, timings):
    # Reuse the same immutable universe and session convention as the 03F standard workload.
    sys.path.insert(0, str(Path.cwd() / "tests"))
    from technical_case import config

    case = config(n=625, sessions=30, warmup=274, model="F0", seed=request.model.seed)
    lookup = {row.issuer: row for row in request.companies}
    assert case.world_id == request.model.world
    calendar = case.calendar()
    oldest_open = calendar.at(case.initial_index + 1)
    known = {}
    for listing in case.listings:
        row = lookup[listing.issuer_id]
        count = scaled_opening(economics.issuer_traits(request.model, row.issuer)).shares
        at = moment(FiscalQuarter.from_start(request.model.origin))
        known[row.issuer] = KnownShares(
            request.model.world, row.issuer, count, at, at, f"fixture:opening:{row.issuer}"
        )
    bridge = {
        item.entity_id: known[item.issuer_id].benchmark_input(item, oldest_open)
        for item in case.listings
    }
    catalogue = Catalogue.load(Path.cwd() / "contracts")
    assert case.initial_index == -274 and case.stop_index == 30
    market = generate(
        case,
        root,
        catalogue,
        shares=bridge,
        revision=identity.generator_revision,
        lock=identity.dependency_lock_sha256,
        timings=timings,
    )
    final = calendar.at(case.stop_index - 1)
    listings = {row.entity_id: row for row in case.listings}
    quotes = {}
    for bar in json_rows(market / "public/native/market_bars.jsonl"):
        assert bar["session_index"] == final.index
        listing = listings[bar["listing_id"]]
        ref = f"benchmark:close:{final.date}:{listing.entity_id}"
        quotes[listing.issuer_id] = ClosingQuote(
            request.model.world,
            listing,
            final,
            bar["close"],
            parse_stamp(bar["available_at"]),
            ref,
            bar["basis_id"],
        )
    return market, catalogue, final.close_utc + timedelta(minutes=30), quotes, known


def validation(history, snapshot, request, identity, cutoff, quotes, shares):
    totals, coverage = Counter(), Counter()
    snapshots = _companies(snapshot / OBS)
    try:
        for item, (key, records), (value_key, values) in zip(
            request.companies,
            iter_history_records(
                history, request, identity.generator_revision, identity.dependency_lock_sha256
            ),
            snapshots,
            strict=True,
        ):
            assert key == value_key
            totals.update(audit_history(records, item))
            results = {row["field"]: row for row in values}
            reports, notice = observable_inputs(records, *key)
            audit_observations(
                results,
                reports,
                cutoff,
                quote=quotes.get(key[1]),
                shares=(shares[key[1]],) if key[1] in shares else (),
                distress=notice,
            )
            coverage.update(f"{name}:{row['status']}" for name, row in results.items())
    finally:
        snapshots.close()
    return dict(totals), dict(coverage)


def trial(kind, population, quarters, repeat, output):
    start = perf_counter()
    revision, tree = subprocess.check_output(
        ["git", "rev-parse", "HEAD", "HEAD^{tree}"], text=True
    ).splitlines()
    assert not subprocess.check_output(["git", "status", "--porcelain"], text=True)
    lock = sha256(Path("uv.lock").read_bytes()).hexdigest()
    root = output / f"{kind}-{population}x{quarters}-{repeat}"
    root.mkdir(parents=True)
    for path in ("finance", "snapshot", "market", "reuse"):
        (root / path).mkdir()
    seed = 933700 + repeat
    model = Economy(seed, "world:SYNTECH", ORIGIN, capex_sd=0.005)
    if kind == "integrated":
        sys.path.insert(0, str(Path.cwd() / "tests"))
        from technical_case import config

        prototype = config(n=population, sessions=30, warmup=274, seed=seed)
        population_spec = tuple(
            CompanyInput(listing.issuer_id, listing.sector_id) for listing in prototype.listings
        )
    else:
        population_spec = tuple(inputs(population))
    request = HistoryRequest(model, population_spec, quarters)
    identity = request.identity(revision, lock)
    timing, timed = profiler()
    history_path = timed("history_generation_and_publication_s", publish_histories)(
        root / "finance", request, revision, lock
    )
    market = catalogue = None
    quotes = shares = {}
    market_phases = {}
    if kind == "integrated":
        market, catalogue, cutoff, quotes, shares = timed("market_core_s", market_inputs)(
            request, root / "market", identity, market_phases
        )
    else:
        quarter = FiscalQuarter.from_start(ORIGIN)
        for _ in range(quarters):
            quarter = FiscalQuarter.from_start(quarter.end)
        cutoff = moment(quarter) + timedelta(days=36)
    snapshot = timed("observation_admission_compile_and_publication_s", native_snapshot)(
        root / "snapshot", request, history_path, identity, cutoff, quotes, shares, timed
    )
    cold = perf_counter() - start
    timings_cold = dict(timing)
    memory = peak_memory()
    totals, coverage = timed("finance_independent_validation_s", validation)(
        history_path, snapshot, request, identity, cutoff, quotes, shares
    )
    reuse = None
    market_check = None
    if market is not None:
        verified = perf_counter()
        verify_run(market, catalogue)
        market_check = check_portfolios(market)
        timing["market_independent_verification_s"] = perf_counter() - verified
        if repeat == 1:
            started = perf_counter()
            same = native_snapshot(
                root / "reuse",
                request,
                history_path,
                identity,
                cutoff,
                quotes,
                shares,
                lambda _, call: call,
            )
            reuse = perf_counter() - started
            assert sha256((same / OBS).read_bytes()).digest() == (
                sha256((snapshot / OBS).read_bytes()).digest()
            )

    def disk(path):
        return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())

    return {
        "profile": kind,
        "issuers": population,
        "quarters": quarters,
        "trial": repeat,
        "candidate": revision,
        "tree": tree,
        "lock": lock,
        "seed": seed,
        "market_sessions": 30 if market else 0,
        "complete_warmup_bars": 273 if market else 0,
        "warmup_calendar_sessions": 274 if market else 0,
        "cold_generate_compile_write_s": cold,
        "cold_peak_working_set_mib": memory,
        "peak_working_set_mib": peak_memory(),
        "financial_phases": dict(timing),
        "measured_cold_phases": timings_cold,
        "market_core_phases": market_phases,
        "market_integrity_numeric_check": market_check,
        "history_bytes": disk(history_path),
        "snapshot_bytes": disk(snapshot),
        "core_market_bytes": disk(market) if market else 0,
        "warm_history_reuse_s": reuse,
        "counts": totals,
        "coverage": coverage,
        "history_run_id": identity.run_id,
        "evaluation_cutoff": cutoff.isoformat(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "worker_total_s": perf_counter() - start,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--worker", nargs=4, metavar=("KIND", "ISSUERS", "QUARTERS", "REPEAT"))
    parser.add_argument("--profile", choices=("finance", "integrated"))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if args.worker:
        kind, count, quarters, repeat = args.worker
        print(json.dumps(trial(kind, int(count), int(quarters), int(repeat), args.output)))
        return
    with (args.output / f"{args.profile or 'all'}-benchmarks.jsonl").open(
        "x", encoding="utf8"
    ) as raw:
        for kind, population, quarters, repeat in MATRIX:
            if not args.profile or kind == args.profile:
                result = subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        __file__,
                        str(args.output),
                        "--worker",
                        kind,
                        str(population),
                        str(quarters),
                        str(repeat),
                    ],
                    capture_output=True,
                    text=True,
                )
                if result.returncode:
                    print(result.stderr, file=sys.stderr)
                    result.check_returncode()
                row = json.loads(result.stdout)
                raw.write(json.dumps(row, sort_keys=True) + "\n")
                raw.flush()
                print(
                    kind,
                    population,
                    quarters,
                    repeat,
                    row["cold_generate_compile_write_s"],
                    row["worker_total_s"],
                    flush=True,
                )


if __name__ == "__main__":
    if os.name != "nt":
        raise SystemExit("The owner workload measures native Windows peak working set")
    main()
