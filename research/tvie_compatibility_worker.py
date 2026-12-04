"""Run only with a frozen TVIE interpreter in a disposable directory; never import SDO."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from collections import Counter
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from urllib.parse import quote

REVISIONS = {
    "v1.7.3": (
        "530a8dc9376a444bb1a265dbbbc9f96a7db1d347",
        "a2bbe8b42dceca06f8469c6637b438e906b73e3a",
    ),
    "v1.7.4": (
        "6b4bc94efd52fdb97d48d7337dbfa526272537aa",
        "0d281189577af3acd5cff6d44ee35882187f313c",
    ),
}


def sha(payload):
    return hashlib.sha256(payload).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()


def verify_checkout(checkout, tag):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(checkout), *args], text=True).splitlines()

    identity = tuple(git("rev-parse", "HEAD", "HEAD^{tree}"))
    attached = subprocess.run(
        ["git", "-C", str(checkout), "symbolic-ref", "--quiet", "HEAD"],
        stdout=subprocess.DEVNULL,
        check=False,
    )
    if attached.returncode != 1:
        raise ValueError("Use a disposable detached TVIE checkout")
    if identity != REVISIONS[tag] or git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Consumer checkout differs from the exact frozen clean candidate")
    return {"tag": tag, "commit": identity[0], "tree": identity[1]}


def memory():
    if os.name != "nt":
        from resource import RUSAGE_SELF, getrusage

        return getrusage(RUSAGE_SELF).ru_maxrss / 1024
    import psutil

    result = psutil.Process().memory_info()
    return getattr(result, "peak_wset", result.rss) / 2**20


def local_only(event, args):
    if event in {"socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyname_ex"}:
        if args[0] not in {"127.0.0.1", "::1", "localhost", None}:
            raise PermissionError("External name resolution is disabled")
    if event in {"socket.connect", "socket.bind"}:
        address = args[1]
        if not (type(address) is tuple and address[0] in {"127.0.0.1", "::1"}):
            raise PermissionError("Only the worker's local in-process transport is allowed")


def math_payload(snapshot):
    summary = snapshot.summary()
    return {
        key: summary[key]
        for key in (
            "rows",
            "assessmentEvidence",
            "unavailableReasons",
            "inputReadiness",
            "sector",
            "marketContext",
        )
    } | {"pareto": snapshot.pareto()}


def bindings(imported):
    import numpy as np

    normalized = {}
    for field in imported.fields.values():
        key = field.key
        if field.kind in {"number", "rate"}:
            okay = np.isfinite(imported.n(key))
        else:
            okay = imported.t(key) != ""
        normalized[key] = {
            "role": field.role,
            "unit": field.unit,
            "normalized_rows": int(okay.sum()),
        }
    return normalized


def detail(snapshot):
    data = math_payload(snapshot)
    sample = [
        row
        for i, row in enumerate(data["rows"])
        if i < 11 or row.get("symbol") in {"SYN000071", "SYN000567"}
    ]
    consumption = {"stock": bindings(snapshot.stock)}
    if snapshot.etf is not None:
        consumption["etf"] = bindings(snapshot.etf)
    status = Counter(row.get("setup") for row in data["rows"])
    return data | {
        "normalized_bindings": consumption,
        "setups": dict(status),
        "traces": {row["id"]: snapshot.explain(row["id"]) for row in sample},
    }


def known_fixtures(calculate, prototype):
    fixtures = prototype / "fixtures"
    check = {}
    for name, stock, etf in (
        ("phase04_reference", "reference_stocks_16.csv", None),
        ("exact_registered_mirror", "mirror_stocks_113.csv", "mirror_etfs_20.csv"),
    ):
        supplied = (fixtures / stock).read_bytes()
        sector = (fixtures / etf).read_bytes() if etf else None
        result = calculate(supplied, sector)
        check[name] = detail(result) | {
            "stock_sha256": sha(supplied),
            "etf_sha256": sha(sector) if sector else None,
        }
        reference = hashlib.sha256(canonical(math_payload(result))).hexdigest()
        check[name]["math_sha256"] = reference
    return check


def read_inputs(item):
    start = perf_counter()
    files = {}
    for layout in ("stock", "etf"):
        path = Path(item[layout]["path"])
        payload = path.read_bytes()
        if sha(payload) != item[layout]["sha256"]:
            raise ValueError("Worker received a different snapshot payload")
        files[layout] = payload
    return files, perf_counter() - start


def context_for(item, identity, operational, assumptions):
    values = dict(
        stock_observed_at=item["stock_available"],
        etf_observed_at=item["fund_available"],
        settled_daily=True,
        research=assumptions(
            annual_comparable=True,
            donchian_inclusive=True,
            sector_proxies=True,
            dividend_same_ttm=True,
        ),
    )
    if identity["tag"] == "v1.7.3":
        values["processing_permitted"] = True
    return operational(**values)


def run(checkout, tag, request_path, destination):
    startup = perf_counter()
    identity = verify_checkout(checkout, tag)
    request = json.loads(request_path.read_bytes())
    worker = Path.cwd()
    if worker == checkout or any(worker.iterdir()):
        raise ValueError("Start the worker from a new, empty scratch directory")
    os.environ["TVIE_DB_PATH"] = str(worker / "default-disabled.sqlite")
    os.environ["TVIE_LOG_DIR"] = str(worker / "diagnostics")
    for proxy in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        os.environ.pop(proxy, None)
    sys.dont_write_bytecode = True
    sys.addaudithook(local_only)
    prototype = checkout / "prototype"
    sys.path.insert(0, str(prototype))
    from fastapi.testclient import TestClient
    from tvie import InputError, calculate
    from tvie.api import create_app, replay_identity, source_metadata
    from tvie.operational import OperationalImport, ResearchAssumptions
    from tvie.storage import ReplayMetadata, SnapshotArchive

    identity["dependencies"] = {
        name: version(name)
        for name in ("numpy", "pandas", "polars", "exchange-calendars", "tzdata", "fastapi")
    }
    runtime = replay_identity()
    result = {
        "identity": identity,
        "runtime": runtime.model_dump(),
        "startup_s": perf_counter() - startup,
        "snapshots": [],
    }
    if request["fixtures"]:
        result["fixtures"] = known_fixtures(calculate, prototype)
    if request["mutations"]:
        result["mutations"] = {}
        for name, item in request["mutations"].items():
            files, _ = read_inputs(item)
            context = context_for(item, identity, OperationalImport, ResearchAssumptions)
            try:
                candidate = calculate(
                    files["stock"], files["etf"], context=context, evaluation_at=item["evaluation"]
                )
            except InputError as exc:
                result["mutations"][name] = {"status": "REJECTED", "reason": str(exc)}
            else:
                summary = candidate.summary()
                result["mutations"][name] = {
                    "status": "ADMITTED",
                    "counts": summary["counts"],
                    "readiness": summary["inputReadiness"],
                    "unavailable": summary["unavailableReasons"],
                }
    database = worker / "fictional-history.sqlite"
    archive = SnapshotArchive(database)
    records = []
    load_started = perf_counter()
    for item in request["snapshots"]:
        files, read_s = read_inputs(item)
        context = context_for(item, identity, OperationalImport, ResearchAssumptions)
        stamp = perf_counter()
        snap = calculate(
            files["stock"], files["etf"], context=context, evaluation_at=item["evaluation"]
        )
        calculate_s = perf_counter() - stamp
        summary = snap.summary()
        scores = [
            {
                "id": row["id"],
                "scores": row["scores"],
                "setup": row["setup"],
                "profiles": row["profiles"],
            }
            for row in summary["rows"]
        ]
        stamp = perf_counter()
        schema = (
            {"schema_version": 1, "retain_permitted": True}
            if tag == "v1.7.3"
            else {"schema_version": 2}
        )
        save = ReplayMetadata(
            **schema,
            evaluated_at=snap.evaluated_at,
            context=context,
            identity=runtime,
            stock=source_metadata(files["stock"], snap.stock),
            etf=source_metadata(files["etf"], snap.etf),
        )
        identifier = archive.save(files["stock"], files["etf"], save)
        archive_s = perf_counter() - stamp
        records.append((identifier, scores))
        report = {
            "date": item["date"],
            "treatment": item["treatment"],
            "read_verify_s": read_s,
            "calculate_s": calculate_s,
            "archive_save_s": archive_s,
            "source_bytes": sum(map(len, files.values())),
            "engine_timings": snap.timings,
            "rows": snap.stock.size,
            "assessment": summary["assessmentEvidence"],
            "unavailable": summary["unavailableReasons"],
            "readiness": summary["inputReadiness"],
            "scores_sha256": sha(canonical(scores)),
            "evaluated_at": snap.evaluated_at,
        }
        if request["details"]:
            report["detail"] = detail(snap)
        result["snapshots"].append(report)
    result["initial_import_calculation_archive_s"] = perf_counter() - load_started
    if records:
        startup = perf_counter()
        # Start the ordinary API on an empty archive first, then copy the sealed
        # research SQLite file to its disposable path before any requests.
        restore_db = worker / "replay.sqlite"
        with TestClient(create_app(restore_db), base_url="http://127.0.0.1") as client:
            import sqlite3

            with sqlite3.connect(database) as source, sqlite3.connect(restore_db) as target:
                source.backup(target)
            result["replay_app_startup_s"] = perf_counter() - startup
            replay_started = perf_counter()
            generation = client.get("/api/history").json()["generation"]
            for report, (identifier, expected) in zip(result["snapshots"], records, strict=True):
                stamp = perf_counter()
                response = client.post(
                    f"/api/history/{identifier}/restore",
                    params={"version": generation},
                    json={"allow_recalculation": False},
                )
                response.raise_for_status()
                actual = response.json()
                report["restore_s"] = perf_counter() - stamp
                restore = [
                    {
                        "id": row["id"],
                        "scores": row["scores"],
                        "setup": row["setup"],
                        "profiles": row["profiles"],
                    }
                    for row in actual["rows"]
                ]
                if (
                    restore != expected
                    or not actual["archive"]["restored"]
                    or actual["archive"]["recalculated"]
                ):
                    raise ValueError(
                        "TVIE restore changed frozen scores, strategy results or evidence"
                    )
                generation = actual["generation"]
                report["restored_equal"] = True
            result["replay_total_s"] = perf_counter() - replay_started
            if request["details"]:
                listing = records[-1][1][0]["id"]
                route = client.get(
                    "/api/company/" + quote(listing, safe=""), params={"version": generation}
                )
                route.raise_for_status()
                result["restored_company_trace"] = route.json()
                result["history_items"] = client.get("/api/history").json()["items"]
                # A no-retention request exercises normal import admission separately from replay.
                item = request["snapshots"][-1]
                files, _ = read_inputs(item)
                context = context_for(item, identity, OperationalImport, ResearchAssumptions)
                upload = client.post(
                    "/api/import",
                    json={layout: raw.decode("utf-8") for layout, raw in files.items()}
                    | {"context": asdict(context)},
                )
                upload.raise_for_status()
                body = upload.json()
                result["ordinary_import_api"] = {
                    "status_code": upload.status_code,
                    "rows": body["counts"]["rows"],
                    "runtime_cutoff": body["snapshotContext"]["evaluatedAt"],
                    "archived": "archive" in body,
                }
    result["peak_working_set_mib"] = memory()
    result["archive_bytes"] = sum(path.stat().st_size for path in worker.glob("*.sqlite"))
    destination.write_bytes(canonical(result) + b"\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", required=True, type=Path)
    parser.add_argument("--tag", required=True, choices=REVISIONS)
    parser.add_argument("--request", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    run(args.checkout.resolve(), args.tag, args.request.resolve(), args.output.resolve())


if __name__ == "__main__":
    main()
