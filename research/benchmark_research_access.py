"""Measure the incumbent or candidate on an identical retained public view."""

import argparse
import cProfile
import ctypes
import os
import platform
import pstats
import shutil
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from time import perf_counter, process_time

from sdo._contracts import canonical_json, digest, strict_json
from sdo.compatibility.blinded import verify_view
from sdo.predictions import (
    PREDICTIONS,
    freeze_integrated,
    score_integrated,
    verify_integrated_predictions,
)


class ProcessMemory(ctypes.Structure):
    _fields_ = [("size", ctypes.c_ulong), ("faults", ctypes.c_ulong)] + [
        (name, ctypes.c_size_t)
        for name in (
            "peak",
            "working_set",
            "peak_paged",
            "paged",
            "peak_nonpaged",
            "nonpaged",
            "page_file",
            "peak_page_file",
        )
    ]


def counters():
    if os.name != "nt":
        import resource

        return {"peak_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024}
    handle = ctypes.windll.kernel32.GetCurrentProcess
    handle.restype = ctypes.c_void_p
    process = handle()
    memory = ProcessMemory()
    memory.size = ctypes.sizeof(memory)
    ctypes.windll.psapi.GetProcessMemoryInfo(
        ctypes.c_void_p(process), ctypes.byref(memory), memory.size
    )
    io = (ctypes.c_ulonglong * 6)()
    ctypes.windll.kernel32.GetProcessIoCounters(ctypes.c_void_p(process), ctypes.byref(io))
    return {"peak_mib": memory.peak / 2**20, "read_bytes": io[3], "written_bytes": io[4]}


def run(view, output, implementation, count, profile, historical, prepared=None):
    output.mkdir(parents=True, exist_ok=True)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    lock = digest(Path("uv.lock").read_bytes())
    stages = {}

    def phase(name, action, *, traced=False):
        start = perf_counter()
        cpu = process_time()
        before = counters()
        profiler = cProfile.Profile() if traced and profile else None
        if profiler:
            profiler.enable()
        value = action()
        if profiler:
            profiler.disable()
        after = counters()
        stages[name] = {
            "wall_s": perf_counter() - start,
            "cpu_s": process_time() - cpu,
            "peak_mib_through_phase": after["peak_mib"],
            **{k: after[k] - before[k] for k in ("read_bytes", "written_bytes") if k in after},
            "profiled": bool(profiler),
        }
        if profiler:
            with (output / f"{name}.profile.txt").open("w", encoding="utf-8") as stream:
                pstats.Stats(profiler, stream=stream).strip_dirs().sort_stats(
                    "cumulative"
                ).print_stats(35)
                pstats.Stats(profiler, stream=stream).strip_dirs().sort_stats(
                    "tottime"
                ).print_stats(25)
        print(name, stages[name], flush=True)
        return value

    methods = ("close-return-30",) if historical else ("observed-close", "reported-revenue")
    if implementation == "reuse":
        from sdo.compatibility.research import ResearchReceipt, open_research, prepare_research

        if prepared is None:
            path, receipt = phase(
                "prepare",
                lambda: prepare_research(view, output, methods, revision=revision, lock=lock),
            )
            (output / "admission.json").write_bytes(
                canonical_json({"projection": path.name, "receipt": asdict(receipt)}) + b"\n"
            )
        else:
            retained = strict_json(prepared.read_bytes())
            fields = retained["receipt"]
            receipt = ResearchReceipt(
                **(
                    fields
                    | {
                        "source_files": tuple(tuple(row) for row in fields["source_files"]),
                        "interval": tuple(fields["interval"]),
                        "methods": tuple(fields["methods"]),
                    }
                )
            )
            path = prepared.parent / retained["projection"]
        admitted = phase(
            "reopen",
            lambda: open_research(
                path, receipt, revision=revision, lock=lock, cutoff=receipt.cutoff
            ),
        )
        sha = receipt.source_view_sha256
        files = receipt.source_files
        phase("kernel-only", lambda: score_integrated(admitted, "1" * 32, methods[0]))
    else:
        manifest = phase("full-view-verification", lambda: verify_view(view), traced=True)
        admitted = view
        sha = manifest["manifest_sha256"]
        files = [(row["path"], row["size"], row["sha256"]) for row in manifest["files"]]
    hashes = []
    for i in range(count):
        method = methods[i % len(methods)]
        experiment = f"{i + 1:032x}"
        path = phase(
            f"freeze-{i + 1}",
            lambda: freeze_integrated(
                admitted,
                output,
                experiment=experiment,
                method=method,
                revision=revision,
                lock=lock,
                restricted=False,
            ),
        )
        _, rows = phase(f"verify-{i + 1}", lambda: verify_integrated_predictions(path, admitted))
        hashes.append(
            {
                "method": method,
                "count": len(rows),
                "prediction_sha256": digest((path / PREDICTIONS).read_bytes()),
            }
        )
    result = {
        "implementation": implementation,
        "scope": "Trusted process timing and phase-level I/O transfers",
        "revision": revision,
        "lock": lock,
        "python": sys.version,
        "platform": platform.platform(),
        "view_sha256": sha,
        "view_sizes": files,
        "free_disk_bytes": shutil.disk_usage(output).free,
        "stages": stages,
        "predictions": hashes,
    }
    (output / "measurement.json").write_bytes(canonical_json(result) + b"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("view", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--implementation", choices=("incumbent", "reuse"), default="incumbent")
    parser.add_argument("--count", type=int, default=2)
    parser.add_argument("--profile", action="store_true")
    parser.add_argument("--historical", action="store_true")
    parser.add_argument("--prepared", type=Path, help="Evaluator-held admission record")
    options = parser.parse_args()
    run(
        options.view.resolve(),
        options.output.resolve(),
        options.implementation,
        options.count,
        options.profile,
        options.historical,
        options.prepared,
    )
