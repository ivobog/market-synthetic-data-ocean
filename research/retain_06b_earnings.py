"""Reuse the sealed 04D/04E development information and fixed market treatments."""

import argparse
import shutil
import subprocess
from pathlib import Path
from time import perf_counter

from sdo._contracts import canonical_json, digest, strict_json
from sdo.artifacts import RunManifest
from sdo.core import CONTEXT, generate
from sdo.earnings.admission import admit_history
from sdo.earnings.model import Mechanism, ResponsePolicy
from sdo.earnings.plan import ResponsePlan
from sdo.finance.model import time_from_record
from sdo.lab.study_admission import _file_digest
from sdo.market.spec import MarketConfig
from sdo.technical import Catalogue, ShareCount


def fact(path):
    manifest = (path / "run_manifest.json").read_bytes()
    meta = RunManifest.from_bytes(manifest)
    revision = meta.identity.generator_revision
    tree = subprocess.check_output(["git", "rev-parse", revision + "^{tree}"], text=True).strip()
    return {"root": str(path), "digest": digest(manifest), "revision": revision, "tree": tree}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("standard", type=Path)
    parser.add_argument("reversal", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--release-window", action="store_true")
    args = parser.parse_args()
    standard, root = args.standard.resolve(), args.output.resolve()
    root.mkdir()
    record = strict_json((standard / "measurement.json").read_bytes())
    information = standard / "information" / record["information_run"]
    markets = {
        name: standard / name / record["treatments"][name]["run"] for name in ("efficient", "pead")
    }
    markets["reversal"] = args.reversal.resolve()
    context = strict_json((markets["efficient"] / CONTEXT).read_bytes())
    for mode, path in markets.items():
        other = strict_json((path / CONTEXT).read_bytes())
        assert (
            all(other[k] == context[k] for k in ("market", "shares"))
            and other["earnings_response"]["information_run_id"] == information.name
            and other["earnings_response"]["mechanism"] == mode
        ), mode
    report = {
        "information": {
            "root": str(information),
            "digest": _file_digest(information / "run_manifest.json"),
        },
        "markets": {mode: fact(path) for mode, path in markets.items()},
        "retention": "Fictional 04D standard development world and exact shared information",
    }
    plan = root / "sources.json"
    plan.write_bytes(canonical_json(report) + b"\n")
    seed = context["earnings_response"]["response_seed"]
    identity = RunManifest.from_bytes((information / "run_manifest.json").read_bytes()).identity
    history = admit_history(information, expected_identity=identity)
    config = MarketConfig.from_json(canonical_json(context["market"]))
    mechanisms = (Mechanism.RISK, Mechanism.ATTENTION, Mechanism.REVISION)
    if args.release_window:
        amended = context["market"]
        experiment = amended["experiment"]
        experiment["calendar"]["origin"] = "2023-11-03"
        experiment["warmup"]["sessions"] = 1
        calendar = MarketConfig.from_json(canonical_json(amended)).calendar()
        experiment["horizon"] = next(
            index for index in range(1, 65) if calendar.at(index).date.isoformat() > "2024-01-05"
        )
        config = MarketConfig.from_json(canonical_json(amended))
        report["markets"] = {}
        report["retention"] = "Frozen November 3 release-calendar amendment; shared 04D history"
        report["release_window"] = ["2023-11-03", "2024-01-05"]
        plan.write_bytes(canonical_json(report) + b"\n")
        mechanisms = (Mechanism.EFFICIENT, Mechanism.PEAD, Mechanism.REVERSAL, *mechanisms)
    shares = {
        row["listing_id"]: ShareCount(
            row["shares"], time_from_record(row["known_at"]), row["source_id"]
        )
        for row in context["shares"]
    }
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    lock = digest(Path("uv.lock").read_bytes())
    catalogue = Catalogue.load(Path("contracts"))
    start = perf_counter()
    for mechanism in mechanisms:
        if perf_counter() - start >= 720 or shutil.disk_usage(root).free < 4 * 2**30:
            break
        output = root / mechanism.value
        output.mkdir()
        before = perf_counter()
        run = generate(
            config,
            output,
            catalogue,
            shares=shares,
            response=ResponsePlan(config, history, ResponsePolicy(seed, mechanism)),
            revision=revision,
            lock=lock,
            history="observed",
        )
        report["markets"][mechanism.value] = fact(run) | {"generation_s": perf_counter() - before}
        stage = root / "sources.next.json"
        stage.write_bytes(canonical_json(report) + b"\n")
        stage.replace(plan)
        print(mechanism.value, report["markets"][mechanism.value]["generation_s"], flush=True)


if __name__ == "__main__":
    main()
