"""Off-line orchestration over verified synthetic artifacts and frozen TVIE workers."""

import argparse
import csv
import io
import json
import os
import subprocess
import tempfile
from pathlib import Path
from statistics import median
from time import perf_counter

from sdo._contracts import canonical_json, digest
from sdo.compatibility.verification import admit, verify_dataset
from sdo.technical import Catalogue

WORKER = Path(__file__).with_name("tvie_compatibility_worker.py").resolve()
BUDGETS = {2: 2.0, 5: 5.0, 30: 20.0}


def rows_for(root, manifest):
    entries = {item["path"]: item for item in manifest["files"]}
    for row in manifest["snapshot_metadata"]:
        inputs = {}
        for layout in ("stock", "etf"):
            name = f"{row['prefix']}/{layout}.csv"
            inputs[layout] = {"path": str(root / name), "sha256": entries[name]["sha256"]}
        yield row | inputs


def run_worker(args, request, filename):
    output = args.output / filename
    with tempfile.TemporaryDirectory(prefix="tvie-worker-", dir=args.output) as folder:
        work = Path(folder)
        instructions = work / "request.json"
        instructions.write_bytes(canonical_json(request))
        runtime = work / "runtime"
        runtime.mkdir()
        env = {
            key: val for key, val in os.environ.items() if not key.startswith(("PYTHON", "TVIE_"))
        }
        env.update({"TMP": str(work), "TEMP": str(work), "TMPDIR": str(work)})
        subprocess.run(
            [
                str(args.python),
                "-I",
                str(WORKER),
                "--tag",
                args.tag,
                "--checkout",
                str(args.checkout),
                "--request",
                str(instructions),
                "--output",
                str(output),
            ],
            cwd=runtime,
            env=env,
            check=True,
        )
    return json.loads(output.read_bytes())


def mutations(item, output):
    stock = Path(item["stock"]["path"]).read_bytes()
    rows = list(csv.reader(io.StringIO(stock.decode("utf-8"), newline="")))
    header = rows[0]
    index = {name: i for i, name in enumerate(header)}
    amount = index["Total revenue, Trailing 12 months"]
    shares = index["Total common shares outstanding"]
    rate = index["Operating margin %, Trailing 12 months"]
    currency = index["Total revenue, Trailing 12 months - Currency"]
    changed = {}

    def emit(name, action):
        edited = [row[:] for row in rows]
        has_value = next(row for row in edited[1:] if row[amount] and row[shares] and row[rate])
        action(edited, has_value)
        sink = io.StringIO(newline="")
        csv.writer(sink, lineterminator="\r\n").writerows(edited)
        payload = sink.getvalue().encode()
        path = output / f"{name}.csv"
        path.write_bytes(payload)
        changed[name] = item | {"stock": {"path": str(path), "sha256": digest(payload)}}

    def reversed_header(full, _):
        full[0][0], full[0][1] = full[0][1], full[0][0]

    emit("reordered_header", reversed_header)
    emit("renamed_header", lambda full, _: full[0].__setitem__(0, "Symbol revised"))
    emit("incorrect_width", lambda full, _: full[1].append("unexpected"))
    emit(
        "wrong_money_scale", lambda _, row: row.__setitem__(amount, str(float(row[amount]) / 1000))
    )
    emit(
        "wrong_share_scale", lambda _, row: row.__setitem__(shares, str(float(row[shares]) / 1000))
    )
    emit("wrong_rate_scale", lambda _, row: row.__setitem__(rate, str(float(row[rate]) / 100)))
    emit("invalid_currency", lambda _, row: row.__setitem__(currency, "ZZZ"))
    emit("duplicate_identity", lambda full, _: full.append(full[1][:]))
    emit("wrong_industry", lambda _, row: row.__setitem__(4, "Unmapped Fictional Industry"))
    emit("suppressed_to_zero", lambda _, row: row.__setitem__(index["ISIN"], "0"))
    return changed


def benchmark(args, selected, validation):
    aggregate = {}
    for n in args.workloads:
        if len(selected) < n:
            raise ValueError(f"Need {n} selected snapshots")
        trials = []
        for i in range(1, 6):
            report = run_worker(
                args,
                {
                    "fixtures": False,
                    "details": False,
                    "mutations": {},
                    "snapshots": selected[-n:],
                },
                f"replay-{n:02}-{i}.json",
            )
            times = report["snapshots"]
            trials.append(
                {
                    "trial": i,
                    "import_calculate_archive_s": report["initial_import_calculation_archive_s"],
                    "fresh_engine_s": sum(row["calculate_s"] for row in times),
                    "snapshot_read_and_verify_s": sum(row["read_verify_s"] for row in times),
                    "actual_archive_replay_s": report["replay_total_s"],
                    "worker_startup_s": report["startup_s"],
                    "archive_app_startup_s": report["replay_app_startup_s"],
                    "peak_working_set_mib": report["peak_working_set_mib"],
                    "snapshot_bytes": sum(row["source_bytes"] for row in times),
                    "score_rows_per_snapshot": [row["rows"] for row in times],
                }
            )
            print(json.dumps({"snapshots": n, **trials[-1]}), flush=True)
        scores = [row["actual_archive_replay_s"] for row in trials]
        peak = max(row["peak_working_set_mib"] for row in trials)
        aggregate[n] = {
            "trials": trials,
            "median_s": median(scores),
            "maximum_s": max(scores),
            "maximum_peak_working_set_mib": peak,
            "median_target_s": BUDGETS[n],
            "peak_limit_mib": 500,
            "status_against_investigation_targets": (
                "PASS" if median(scores) < BUDGETS[n] and peak < 500 else "FAIL"
            ),
        }
    (args.output / "replay-summary.json").write_bytes(
        canonical_json(
            {
                "dataset_verified_s": validation,
                "workloads": {str(k): v for k, v in aggregate.items()},
                "boundary": "TVIE archive restore API calls over scored fictional CSV bytes. "
                "application startup and initial import/save excluded from replay",
                "matched_data01": False,
            }
        )
        + b"\n"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--checkout", required=True, type=Path)
    parser.add_argument("--python", required=True, type=Path)
    parser.add_argument("--tag", choices=("v1.7.3", "v1.7.4"), required=True)
    parser.add_argument("--mode", choices=("detail", "benchmark", "audit"), default="detail")
    parser.add_argument("--treatment")
    parser.add_argument("--workloads", nargs="+", choices=BUDGETS, type=int, default=list(BUDGETS))
    parser.add_argument("--mutations", action="store_true")
    args = parser.parse_args()
    args.dataset, args.output = args.dataset.resolve(), args.output.resolve()
    args.checkout, args.python = args.checkout.resolve(), args.python.resolve()
    args.output.mkdir(parents=True, exist_ok=True)
    started = perf_counter()
    if args.mode == "benchmark":
        manifest = admit(args.dataset)
    else:
        manifest, shapes = verify_dataset(args.dataset, Catalogue.load("contracts"))
        result = {
            "seconds": perf_counter() - started,
            "snapshot_shapes": shapes,
            "manifest_sha256": manifest["manifest_sha256"],
        }
        (args.output / "dataset-audit.json").write_bytes(canonical_json(result) + b"\n")
        if args.mode == "audit":
            return
    validation = perf_counter() - started
    selected = [
        row
        for row in rows_for(args.dataset, manifest)
        if not args.treatment or row["treatment"] == args.treatment
    ]
    if args.mode == "benchmark":
        benchmark(args, selected, validation)
        return
    latest = {}
    for row in selected:
        latest[row["treatment"]] = row
    if not latest:
        raise ValueError("The requested treatment was not found")
    adversarial = {}
    if args.mutations:
        path = args.output / "adversarial"
        path.mkdir(exist_ok=True)
        adversarial = mutations(next(iter(latest.values())), path)
    report = run_worker(
        args,
        {
            "fixtures": True,
            "details": True,
            "snapshots": list(latest.values()),
            "mutations": adversarial,
        },
        "actual-consumer.json",
    )
    print(
        json.dumps(
            {key: report[key] for key in ("identity", "startup_s", "replay_total_s")}, indent=2
        )
    )


if __name__ == "__main__":
    main()
