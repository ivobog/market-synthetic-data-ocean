"""Build SDO-04E CSVs from the sealed SDO-04D standard workload; no provider data."""

import argparse
import json
import subprocess
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from benchmark_company_finance import peak_memory
from benchmark_earnings import workload

from sdo._contracts import canonical_json, digest, strict_json
from sdo.artifacts import verify_artifact
from sdo.calendar import CALENDAR_VERSION, CalendarSpec, SessionCalendar
from sdo.compatibility.dataset import INFORMATION_KINDS, publish_dataset
from sdo.core import generate, verify_run
from sdo.earnings.admission import admit_history
from sdo.earnings.model import Mechanism, ResponsePolicy
from sdo.earnings.plan import ResponsePlan
from sdo.finance.economics import Economy
from sdo.finance.history import CompanyInput, HistoryRequest
from sdo.information.contracts import InformationModel
from sdo.information.engine import InformationEngine
from sdo.market.spec import MarketConfig
from sdo.technical import Catalogue


def market_source(path, catalogue):
    _, manifest = verify_run(path, catalogue, scan=False)
    config = strict_json((path / "truth/run_context.json").read_bytes())["market"]
    return (
        path / "public",
        MarketConfig.from_json(canonical_json(config)),
        manifest["manifest_sha256"],
    )


def check_information(engine, cutoff, root):
    original = strict_json((root / "public/dataset_manifest.json").read_bytes())
    hashes = {kind: sha256() for kind in INFORMATION_KINDS}
    for payload in engine.tape.at(cutoff):
        kind = strict_json(payload)["kind"]
        if kind in hashes:
            hashes[kind].update(payload + b"\n")
    verified = {}
    for file in original["files"]:
        kind = Path(file["path"]).stem
        if kind in hashes:
            if hashes[kind].hexdigest() != file["sha256"]:
                raise ValueError(f"Information replay differs from retained {kind}")
            verified[kind] = file["sha256"]
    if not ({"forecast", "report", "release", "shares", "schedule"} <= verified.keys()):
        raise ValueError("Retained information manifest lacks required source files")
    return original["manifest_sha256"], verified


def run(retained, destination, *, mode, reuse_standard=None):
    started = perf_counter()
    destination.mkdir(parents=True, exist_ok=True)
    evidence = strict_json((retained / "measurement.json").read_bytes())
    revision, tree = subprocess.check_output(
        ["git", "rev-parse", "HEAD", "HEAD^{tree}"], text=True
    ).splitlines()
    lock = digest(Path("uv.lock").read_bytes())
    catalogue = Catalogue.load("contracts")
    timings = {}
    stamp = perf_counter()
    efficient = retained / "efficient" / evidence["treatments"]["efficient"]["run"]
    public, config, source = market_source(efficient, catalogue)
    timings["admit_market_s"] = perf_counter() - stamp
    model = Economy(evidence["seeds"][1], config.world_id, date(2021, 1, 1), capex_sd=0.005)
    request = HistoryRequest(
        model,
        tuple(CompanyInput(row.issuer_id, row.sector_id) for row in config.listings),
        evidence["financial_quarters"],
    )
    calendar = SessionCalendar(
        CalendarSpec(
            "XNYS",
            date(2020, 1, 2),
            date(2019, 1, 1),
            date(2025, 12, 31),
            CALENDAR_VERSION,
        )
    )
    engine = InformationEngine(InformationModel(evidence["seeds"][2], config.world_id), calendar)
    financial = retained / "finance" / evidence["financial_run"]
    stamp = perf_counter()
    engine.add_sealed_history(financial, request, evidence["candidate"], evidence["lock"])
    timings["admit_financial_s"] = perf_counter() - stamp
    stamp = perf_counter()
    market_calendar = config.calendar()
    cutoff = market_calendar.at(config.stop_index - 1).close_utc + timedelta(minutes=30)
    engine.advance(cutoff)
    timings["information_replay_s"] = perf_counter() - stamp
    stamp = perf_counter()
    information = retained / "information" / evidence["information_run"]
    admitted = verify_artifact(information)
    information_hash, verified = check_information(engine, cutoff, information)
    timings["information_reconciliation_s"] = perf_counter() - stamp
    print(json.dumps(timings), flush=True)
    products = {}
    if mode in {"standard", "both"}:
        stamp = perf_counter()
        path = publish_dataset(
            destination,
            catalogue,
            engine,
            [("efficient", public, config, range(evidence["observed_sessions"]), source)],
            revision,
            lock,
            information_source=information_hash,
        )
        products["standard"] = path.name
        timings["standard_export_and_publication_s"] = perf_counter() - stamp
        print(f"STANDARD {path}", flush=True)
    if mode in {"paired", "both"}:
        stamp = perf_counter()
        pead = retained / "pead" / evidence["treatments"]["pead"]["run"]
        pead_public, pead_config, pead_source = market_source(pead, catalogue)
        reversal_root = destination / "reversal-market"
        reversal_root.mkdir(exist_ok=True)
        existing = [entry for entry in reversal_root.iterdir() if not entry.name.startswith(".")]
        if len(existing) > 1:
            raise ValueError("Select an unambiguous retained reversal run")
        if existing:
            reversal = existing[0]
        else:
            shared = admit_history(information, expected_identity=admitted.identity)
            oldest = market_calendar.at(config.initial_index + 1)
            bridge = {
                row.entity_id: engine.issuers[row.issuer_id].shares.benchmark_input(row, oldest)
                for row in config.listings
            }
            reversal = generate(
                config,
                reversal_root,
                catalogue,
                response=ResponsePlan(
                    config, shared, ResponsePolicy(evidence["seeds"][3], Mechanism.REVERSAL)
                ),
                shares=bridge,
                revision=revision,
                lock=lock,
                history="observed",
            )
        rev_public, rev_config, rev_source = market_source(reversal, catalogue)
        timings["paired_market_preparation_s"] = perf_counter() - stamp
        stamp = perf_counter()
        indices = (0, 14, 29)
        path = publish_dataset(
            destination,
            catalogue,
            engine,
            [
                ("efficient", public, config, indices, source),
                ("pead", pead_public, pead_config, indices, pead_source),
                ("reversal", rev_public, rev_config, indices, rev_source),
            ],
            revision,
            lock,
            information_source=information_hash,
        )
        products["paired"] = path.name
        timings["paired_export_and_publication_s"] = perf_counter() - stamp
        print(f"PAIRED {path}", flush=True)
    report = {
        "execution_base": revision,
        "execution_base_tree": tree,
        "lock": lock,
        "retained_history_candidate": evidence["candidate"],
        "retained_history_tree": evidence["tree"],
        "financial_run": evidence["financial_run"],
        "information_run": admitted.identity.run_id,
        "matched_information_files": verified,
        "datasets": products,
        "timings": timings,
        "peak_working_set_mib": peak_memory(),
        "elapsed_s": perf_counter() - started,
    }
    if reuse_standard:
        report["prior_standard_dataset"] = reuse_standard
    (destination / f"generation-{mode}.json").write_bytes(canonical_json(report) + b"\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("retained", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mode", choices=("standard", "paired", "both"), default="both")
    parser.add_argument("--generate-retained", action="store_true")
    args = parser.parse_args()
    if args.generate_retained:
        if args.retained.exists():
            parser.error("Pass a new directory to generate retained histories")
        report = workload(args.retained)
        (args.retained / "measurement.json").write_bytes(canonical_json(report) + b"\n")
    run(args.retained, args.output, mode=args.mode)


if __name__ == "__main__":
    main()
