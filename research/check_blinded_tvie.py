"""Exercise the original frozen TVIE app using CSV from one admitted scoring view."""

import argparse
from pathlib import Path
from types import SimpleNamespace

from run_tvie_compatibility import run_worker

from sdo._contracts import canonical_json
from sdo.artifacts import ArtifactError
from sdo.compatibility.blinded import QualifiedCompatibility, handoff, verify_view


def check(view, frozen_root, output):
    manifest = verify_view(view)
    snapshot = manifest["sessions"][-1]
    entries = {item["path"]: item["sha256"] for item in manifest["files"]}
    item = snapshot | {"treatment": manifest["dataset_id"]}
    for layout in ("stock", "etf"):
        key = f"inputs/{snapshot['date']}/{layout}.csv"
        item[layout] = {"path": str(view / key), "sha256": entries[key]}
    reports = {}
    for version, short in (("v1.7.3", "173"), ("v1.7.4", "174")):
        environment = frozen_root / f"tvie-env{short}"
        python = (
            environment / "Scripts/python.exe"
            if (environment / "Scripts").is_dir()
            else (environment / "bin/python")
        )
        args = SimpleNamespace(
            output=output, python=python, checkout=frozen_root / f"tvie-v{short}", tag=version
        )
        report = run_worker(
            args,
            {"fixtures": False, "details": True, "mutations": {}, "snapshots": [item]},
            f"tvie-{short}.json",
        )
        got = report["snapshots"][0]
        if (
            not got["restored_equal"]
            or got["evaluated_at"].replace("+00:00", "Z") != manifest["cutoff"]
            or report["ordinary_import_api"]["status_code"] != 200
        ):
            raise ArtifactError("Actual TVIE consumer disagreed with the frozen view")
        reports[version] = {
            "consumer": report["identity"],
            "rows": got["rows"],
            "assessment": got["assessment"],
            "scores_and_strategies_sha256": got["scores_sha256"],
            "restored_equal": got["restored_equal"],
            "consumer_receipt": f"tvie-{short}.json",
        }
    same = len({row["scores_and_strategies_sha256"] for row in reports.values()}) == 1
    if not same:
        raise ArtifactError("Frozen TVIE versions disagree on this admitted view")
    return {
        "status": "PASS",
        "view_sha256": manifest["manifest_sha256"],
        "cutoff": manifest["cutoff"],
        "scope": "Frozen TVIE services in a disposable Windows worker with fictional context",
        "os_isolated": False,
        "inputs": {key: item[key]["sha256"] for key in ("stock", "etf")},
        "consumers": reports,
        "equal_scores_and_strategies": same,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("diagnostic", type=Path)
    p.add_argument("frozen_tvies", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--treatment", default="reference")
    p.add_argument("--cutoff", default="2021-05-07T20:30:00Z")
    args = p.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    target = QualifiedCompatibility.admit(args.diagnostic, "contracts")
    view = handoff(target, "contracts", output, treatment=args.treatment, cutoff=args.cutoff)
    receipt = check(view, args.frozen_tvies.resolve(), output)
    (output / "tvie-consumer.json").write_bytes(canonical_json(receipt) + b"\n")


if __name__ == "__main__":
    main()
