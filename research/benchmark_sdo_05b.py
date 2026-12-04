"""Measure fresh cold integrated generation and independent admission as separate phases."""

import argparse
import platform
from pathlib import Path
from time import perf_counter

from benchmark_company_finance import peak_memory
from benchmark_earnings import workload
from prepare_tvie_compatibility import run

from sdo._contracts import canonical_json
from sdo.compatibility.verification import verify_dataset
from sdo.technical import Catalogue

WORKLOADS = {
    "smoke": (100, 5, 32, 4, 30, 500),
    "standard": (625, 30, 274, 12, 60, 500),
    "long": (625, 250, 274, 12, 180, 750),
    "scale1650": (1650, 30, 274, 12, 180, 1024),
    "scale5000": (5000, 30, 274, 12, 180, 1024),
}


def cold(output, profile):
    issuers, sessions, warmup, quarters, seconds, memory = WORKLOADS[profile]
    native = output / "native"
    export = output / "compatibility"
    started = perf_counter()
    evidence = workload(
        native,
        issuers=issuers,
        sessions=sessions,
        warmup=warmup,
        quarters=quarters,
        paired=False,
        validate=False,
    )
    (native / "measurement.json").write_bytes(canonical_json(evidence) + b"\n")
    native_elapsed = perf_counter() - started
    print("NATIVE", native_elapsed, peak_memory(), flush=True)
    compatibility = run(native, export, mode="standard")
    cold_elapsed = perf_counter() - started
    cold_peak = peak_memory()
    print("EXPORT", cold_elapsed, cold_peak, flush=True)
    verification = perf_counter()
    report = {
        "profile": profile,
        "scope": "One fresh integrated efficient F0 treatment plus exact export",
        "native": evidence,
        "compatibility": compatibility,
        "native_s": native_elapsed,
        "cold_generation_compile_write_s": cold_elapsed,
        "cold_working_set_mib": cold_peak,
        "time_limit_s": seconds,
        "memory_limit_mib": memory,
        "platform": platform.platform(),
        "target_missed": cold_elapsed >= seconds if profile == "smoke" else cold_elapsed > seconds,
        "native_plus_export_bytes": sum(
            path.stat().st_size for path in output.rglob("*") if path.is_file()
        ),
        "memory_limit_exceeded": cold_peak > memory,
    }
    (output / "cold-phase.json").write_bytes(canonical_json(report) + b"\n")
    view, snapshots = verify_dataset(
        export / compatibility["datasets"]["standard"], Catalogue.load("contracts")
    )
    report.update(
        admission_s=perf_counter() - verification,
        final_worker_peak_mib=peak_memory(),
        admitted_snapshots=len(snapshots),
        compatibility_sha256=view["manifest_sha256"],
    )
    (output / "measurement.json").write_bytes(canonical_json(report) + b"\n")
    print("ADMISSION", report["admission_s"], report["final_worker_peak_mib"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("profile", choices=WORKLOADS)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    args.output.mkdir(parents=True)
    cold(args.output, args.profile)
