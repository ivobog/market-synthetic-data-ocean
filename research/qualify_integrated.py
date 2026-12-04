"""Generate compact integration evidence and assemble scoped C01–C14 profile ledgers."""

import argparse
import subprocess
import sys
from pathlib import Path
from time import perf_counter

from sdo._contracts import canonical_json, digest, strict_json
from sdo.artifacts import verify_artifact
from sdo.compatibility.verification import verify_dataset
from sdo.core import CONTEXT, verify_run
from sdo.qualification import (
    PROFILE_REQUIREMENTS,
    check_portfolios,
    check_technical,
    combined_verdict,
    integrated_results,
    require,
)
from sdo.technical import Catalogue

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests"))
from qualification_case import integrated_control  # noqa: E402

HISTORY = [
    {"package": "03A–03F", "scope": "typed artifacts, F0, F4-R, technical, portfolio and core"},
    {
        "package": "04A–04D",
        "scope": "A01, B01, C01, D01 and independent numeric and timing oracles",
    },
    {
        "package": "04E",
        "scope": "actual 113/20 TVIE, E01, paired data, retained performance failures",
    },
    {
        "package": "R7",
        "scope": "nine accounting faults and historical statistical pilot; consumed cohort",
    },
]


def save(path, value):
    path.write_bytes(canonical_json(value) + b"\n")


def load(path):
    return strict_json(path.read_bytes())


def identity():
    return subprocess.check_output(
        ["git", "rev-parse", "HEAD", "HEAD^{tree}"],
        cwd=REPO,
        text=True,
    ).splitlines()


def collect(output, *, standard=None, paired=None, treated=None):
    revision, tree = identity()
    lock = digest((REPO / "uv.lock").read_bytes())
    output.mkdir(parents=True, exist_ok=True)
    started = perf_counter()
    diagnostic, receipt = integrated_control(output / "control", revision=revision, lock=lock)
    source = verify_artifact(diagnostic)
    inputs = [receipt["diagnostic_sha256"]]
    receipt["candidate"] = {
        "generator_revision": source.identity.generator_revision,
        "generator_tree": tree,
        "qualification_revision": revision,
        "qualification_tree": tree,
        "config_digest": source.identity.config_sha256,
        "dependency_lock": lock,
        "input_digests": inputs,
        "model_family": "F0 + scoped company and PEAD response",
        "purpose": "Deterministic integrated and blinded compatibility qualification",
        "scope": "Fictional USD regular-session data and retained representative artifacts",
        "population": "11-issuer treated control and selected retained standard/paired inputs",
    }
    receipt["compact_generation_and_admission_s"] = perf_counter() - started
    save(output / "integrated-control.json", receipt)
    catalogue = Catalogue.load(REPO / "contracts")
    for kind, path in (("standard", standard), ("paired", paired)):
        if path is None:
            continue
        started = perf_counter()
        manifest, shapes = verify_dataset(path, catalogue)
        origin = verify_artifact(path)
        sha = manifest["manifest_sha256"]
        inputs.append(sha)
        save(
            output / f"retained-{kind}.json",
            {
                "manifest_sha256": sha,
                "snapshots": len(shapes),
                "original_generator_revision": origin.identity.generator_revision,
                "original_dependency_lock": origin.identity.dependency_lock_sha256,
                "original_config_digest": origin.identity.config_sha256,
                "rows": {
                    layout: sum(row[layout]["rows"] for row in shapes.values())
                    for layout in ("stock", "etf")
                },
                "elapsed_s": perf_counter() - started,
                "validator_revision": revision,
            },
        )
    if treated is not None:
        origin, result = verify_run(treated, catalogue)
        inputs.append(result["manifest_sha256"])
        config = load(treated / CONTEXT)["market"]["experiment"]["model"]["id"]
        save(
            output / "retained-treated-market.json",
            {
                "model_family": config,
                "original_generator_revision": origin.identity.generator_revision,
                "original_dependency_lock": origin.identity.dependency_lock_sha256,
                "original_config_digest": origin.identity.config_sha256,
                "manifest_sha256": result["manifest_sha256"],
                "portfolios": check_portfolios(treated),
                "technical": check_technical(treated),
            },
        )
    save(output / "integrated-control.json", receipt)


def proof(path, observed, reason, *, status="PASS", tolerance=None, support=None):
    return {
        "status": status,
        "observed": observed,
        "reason": reason,
        "oracle_version": "sdo-integrated-deterministic-v1",
        "evidence_path": path.name,
        "evidence_digest": digest(path.read_bytes()),
        "tolerance": tolerance,
        "support_count": support,
    }


def assemble(output, evidence_paths):
    main = output / "integrated-control.json"
    control = load(main)
    parsed = {name: (path, load(path)) for name, path in evidence_paths.items() if path is not None}
    tests = parsed.get("testing")
    exact = "Exact identities, counts and masks under the scoped model"
    numeric = "abs(error) <= 1e-10 + 1e-10 * abs(reference) where applicable"
    native = control["independent"]
    evidence = {
        "C01": proof(
            main,
            control["stock_rows"],
            "Complete typed and sealed compact integrated rows",
            tolerance=exact,
        ),
        "C03": proof(
            main,
            {
                "ledger": native["independent_economy"],
                "disclosed": native["disclosed_statements_reconciled"],
            },
            "Replayed functioning issuers and reconciled every disclosed compact statement",
            tolerance="Exact account and journal units",
        ),
        "C04": proof(
            main,
            control["stock_rows"],
            "Treated native OHLC and embedded stock quote admit",
            tolerance=exact,
        ),
        "C05": proof(
            main,
            native["portfolio_oracle"],
            "Independent treated NAV and prior weights",
            tolerance=numeric,
        ),
        "C07": proof(
            main,
            native["independent_projection_blocks"],
            "Independent forecasts plus E01 historical reconciliation and treated valuation",
            tolerance=numeric,
        ),
        "C09": proof(
            main,
            native["public_tape"],
            "Independent causal publication and consensus tape",
            tolerance=exact,
        ),
        "C10": proof(
            main,
            native["response_oracle"],
            "Full named integrated scenarios deferred",
            status="INCONCLUSIVE",
        ),
        "C11": proof(main, None, "Native Windows read isolation is unqualified", status="BLOCKED"),
        "C12": proof(
            main,
            native["response_oracle"],
            "Independent PEAD kernel mass and causal phase, overlap and source correspondence",
            tolerance=numeric,
        ),
    }
    if "tvie" in parsed:
        path, result = parsed["tvie"]
        require(
            result["status"] == "PASS" and result["equal_scores_and_strategies"],
            "Missing matched frozen TVIE admission",
        )
        evidence["C02"] = proof(
            path,
            result,
            "Frozen TVIE v1.7.3 and v1.7.4 consume scoped CSV",
            tolerance="Exact layouts and matched scores, statuses and ranks",
        )
    if "prefix" in parsed:
        path, result = parsed["prefix"]
        evidence["C08"] = proof(
            path,
            result,
            "Generated horizon and local insertion pass; integrated restore pending",
            status="INCONCLUSIVE",
            tolerance="Exact generated payload bytes",
        )
    if "hosted" in parsed:
        path, result = parsed["hosted"]
        require(result["scoped_linux"]["status"] == "PASS", "Restricted Linux proof unavailable")
        evidence["C11"] = proof(
            path,
            result["scoped_linux"],
            "Scoped Linux process PASS; native Windows isolation BLOCKED",
            status="BLOCKED",
        )
        evidence["C13"] = proof(
            path,
            result["portability"],
            "Cross-platform canonical identities/masks and numeric comparator",
            tolerance=numeric,
        )
        evidence["C09"] = proof(
            path,
            {"tape": native["public_tape"], "future_pair": result["future_pair"]},
            "Qualified clocks and unchanged earlier inputs and predictions after a future change",
            tolerance=exact,
        )
    if "pilot" in parsed:
        path, result = parsed["pilot"]
        evidence["S10"] = proof(
            path,
            {"pilot_worlds": result["pilot_worlds"], "curve": result["curve"]},
            "Independent confirmation belongs to SDO-05B",
            status="NOT_RUN",
        )
    held = output / "retained-treated-market.json"
    if held.exists():
        native_held = load(held)
        evidence["C06"] = proof(
            held,
            native_held["technical"],
            "Independent treated SMA20 plus accepted indicator mask controls",
            tolerance=numeric,
        )
    if tests:
        path, result = tests
        admission = result.get("admission", {})
        wheel = result.get("wheel", {})
        wheel_status = wheel.get("status", "NOT_RUN")
        if wheel_status == "PASS" and wheel.get("clean_installed_smoke_network_guard") is not True:
            wheel_status = "INCONCLUSIVE"
        evidence["C14"] = proof(
            path,
            {"admission": admission, "offline_wheel": wheel},
            "Scoped artifact integrity and network-guarded installed-wheel evidence",
            status=combined_verdict((admission.get("status", "NOT_RUN"), wheel_status)),
            tolerance=exact,
        )
        if wheel:
            evidence["SMOKE"] = proof(
                path, wheel, "Published core-only offline wheel probe", status=wheel_status
            )
    if "performance" in parsed:
        path, result = parsed["performance"]
        evidence["WORKLOADS"] = proof(
            path,
            result,
            "Preserved timed boundaries and scoped engineering status",
            status="FAIL",
        )
    science = {}
    if "science" in parsed:
        path, result = parsed["science"]
        for check in ("S07", "S08", "S10"):
            if check in result:
                entry = result[check]
                science[check] = (
                    entry["profiles"],
                    proof(path, entry["result"], entry["reason"], status=entry["status"]),
                )
    qualification_revision, qualification_tree = identity()
    for profile in PROFILE_REQUIREMENTS:
        provenance = control["candidate"] | {
            "qualification_revision": qualification_revision,
            "qualification_tree": qualification_tree,
        }
        selected = dict(evidence)
        if profile in {"MARKET-REF", "MARKET-RICH", "FINANCE", "EARNINGS"}:
            # Component acceptances keep their original model and scope.
            provenance["scope"] = "Applicability inventory; model-specific certification pending"
            selected = {
                key: val
                for key, val in selected.items()
                if key in {"C13", "C14"} or (profile in {"FINANCE", "EARNINGS"} and key == "C03")
            }
            provenance["model_family"] = {
                "MARKET-REF": "F0",
                "MARKET-RICH": "F4-R",
                "FINANCE": "scoped operating-company ledger",
                "EARNINGS": "causal earnings response",
            }[profile]
        for check, (profiles, observed) in science.items():
            if profile in profiles:
                selected[check] = observed
        report = integrated_results(profile, provenance, selected, previous=HISTORY)
        save(output / f"profile-{profile}.json", report)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--assemble-only", action="store_true")
    for name in (
        "standard",
        "paired",
        "treated",
        "tvie",
        "prefix",
        "hosted",
        "pilot",
        "performance",
        "science",
        "testing",
    ):
        p.add_argument(f"--{name}", type=Path)
    args = p.parse_args()
    output = args.output.resolve()
    if not args.assemble_only:
        collect(output, standard=args.standard, paired=args.paired, treated=args.treated)
    assemble(
        output,
        {
            name: getattr(args, name)
            for name in (
                "tvie",
                "prefix",
                "hosted",
                "pilot",
                "performance",
                "science",
                "testing",
            )
        },
    )


if __name__ == "__main__":
    main()
