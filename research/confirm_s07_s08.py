"""Bounded execution of the unchanged registered S07/S08 world estimands."""

import argparse
import ctypes
import os
import platform
import shutil
from pathlib import Path
from tempfile import mkdtemp
from time import perf_counter

import numpy as np
from benchmark_research_access import counters
from confirm_s10 import identity
from s07_s08_response import PHASES, PROTOCOL, seed, summarize, world

from sdo._contracts import canonical_json, digest, strict_json
from sdo.public_data import seal_manifest

DESIGN = "sdo-05b-s07-s08-execution-v1"
LANES = ("economics", "information", "market", "response")


def assignments():
    return [
        {"world_index": index, "seeds": {lane: seed("confirmation", index, lane) for lane in LANES}}
        for index in range(1, PHASES["confirmation"][0] + 1)
    ]


def provenance():
    files = ("confirm_s07_s08.py", "s07_s08_response.py", "SDO_04D_S07_S08_PROTOCOL.md")
    return identity() | {
        "s07_s08_sha256": {
            name: digest(Path(__file__).with_name(name).read_bytes()) for name in files
        }
    }


def plan():
    return {
        "design": DESIGN,
        "registered_protocol": PROTOCOL,
        "state": provenance(),
        "worlds": assignments(),
        "tuple_scope": ["worlds", "issuers", "observed", "warmup", "financial_quarters"],
        "scope": PHASES["confirmation"],
    }


def free_memory():
    if os.name != "nt":
        return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")

    class Memory(ctypes.Structure):
        _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [
            (name, ctypes.c_uint64)
            for name in (
                "total_physical",
                "available_physical",
                "total_pagefile",
                "available_pagefile",
                "total_virtual",
                "available_virtual",
                "available_extended_virtual",
            )
        ]

    memory = Memory()
    memory.length = ctypes.sizeof(memory)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
        raise ctypes.WinError()
    return memory.available_physical


class ResourceLimit(RuntimeError):
    pass


def execute(manifest, output, seconds):
    frozen = manifest.read_bytes()
    declared = plan()
    if frozen != seal_manifest(declared):
        raise ValueError("Frozen S07/S08 plan differs from the current source or declared design")
    seal = strict_json(frozen)["manifest_sha256"]
    output.mkdir(parents=True, exist_ok=True)
    start = perf_counter()
    complete = []
    reason = None

    def guard():
        if free_memory() < 768 * 2**20 or shutil.disk_usage(output).free < 4 * 2**30:
            raise ResourceLimit("Reached the available physical-memory or disk reserve")

    for assignment in declared["worlds"]:
        index = assignment["world_index"]
        target = output / f"world-{index:03d}"
        done = target / "world.json"
        if done.exists():
            record = strict_json(done.read_bytes())
            if record["plan_sha256"] != seal or record["seeds"] != assignment["seeds"]:
                raise ValueError("Completed evidence does not match this frozen world")
            for name, sha in record["observed_sha256"].items():
                if digest((target / name).read_bytes()) != sha:
                    raise ValueError("Completed scientific evidence changed")
            complete.append(record)
            continue
        if perf_counter() - start >= seconds:
            reason = "Predeclared wall-time budget reached before next world"
            break
        stage = Path(mkdtemp(prefix=f".{target.name}-", dir=output))
        hashes = {}

        def capture(mode, events, returns, background):
            path = stage / f"{mode.value}.npz"
            with path.open("xb") as stream:
                np.savez(stream, returns=returns, background=background)
            hashes[path.name] = digest(path.read_bytes())
            path = stage / f"{mode.value}-events.jsonl"
            with path.open("xb") as stream:
                for event in events:
                    # Retain day zero and the complete prespecified endpoint separately.
                    row = event | {"windows": {"60": event["windows"]["60"]}}
                    stream.write(canonical_json(row) + b"\n")
            hashes[path.name] = digest(path.read_bytes())

        try:
            guard()
            record = world(
                "confirmation",
                index,
                stage / "history",
                declared["state"]["revision"],
                declared["state"]["source_sha256"]["uv.lock"],
                capture=capture,
                check_resources=guard,
            )
        except ResourceLimit as exc:
            reason = str(exc)
            (stage / "resource-stop.txt").write_text(reason + "\n", encoding="utf-8")
            break
        if record["seeds"] != assignment["seeds"]:
            raise ValueError("Generated seed lanes differ from the sealed assignment")
        record.update(
            plan_sha256=seal,
            observed_sha256=hashes,
            worker=counters(),
            retained_bytes=sum(p.stat().st_size for p in stage.rglob("*") if p.is_file()),
        )
        with (stage / done.name).open("xb") as stream:
            stream.write(canonical_json(record) + b"\n")
        stage.rename(target)
        complete.append(record)
        print(index, record["seconds"], record["retained_bytes"], flush=True)

    summary = summarize(complete, "confirmation") if complete else {"worlds": 0, "estimands": {}}
    status = "NOT_RUN" if not complete else "INCONCLUSIVE"
    if len(complete) == PHASES["confirmation"][0]:
        statuses = {row["verdict"] for row in summary["estimands"].values()}
        if statuses == {"PASS"}:
            status = "PASS"
    summary.update(
        status=status,
        plan_sha256=seal,
        stop_reason=reason,
        elapsed_s=perf_counter() - start,
        platform=platform.platform(),
        world_count_frozen=PHASES["confirmation"][0],
    )
    (output / "summary.json").write_bytes(canonical_json(summary) + b"\n")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("freeze", "run"))
    p.add_argument("path", type=Path)
    p.add_argument("--manifest", type=Path)
    p.add_argument("--budget-seconds", type=int)
    args = p.parse_args()
    if args.mode == "freeze":
        args.path.parent.mkdir(parents=True, exist_ok=True)
        with args.path.open("xb") as stream:
            stream.write(seal_manifest(plan()))
    elif args.manifest and args.budget_seconds and args.budget_seconds > 0:
        execute(args.manifest, args.path, args.budget_seconds)
    else:
        p.error("Run requires a frozen manifest and a positive operational time budget")


if __name__ == "__main__":
    main()
