"""Run and measure the compact generated SDO-06A development procedure."""

import argparse
import os
import subprocess
import sys
from pathlib import Path
from time import perf_counter

from benchmark_research_access import counters

from sdo._contracts import canonical_json, digest
from sdo.lab.contracts import read
from sdo.lab.runner import execute

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from laboratory_case import build, declaration  # noqa: E402


def write(path, data):
    with path.open("xb") as stream:
        stream.write(canonical_json(data) + b"\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--illustrative", action="store_true")
    options = parser.parse_args()
    output = options.output.resolve()
    output.mkdir()
    revision, tree = subprocess.check_output(
        ["git", "rev-parse", "HEAD", "HEAD^{tree}"], text=True
    ).splitlines()
    lock = digest(Path("uv.lock").read_bytes())
    preparation = []
    start = perf_counter()
    root, protocol, assets = build(
        output, revision=revision, lock=lock, tree=tree, preparation=preparation
    )
    setup = perf_counter() - start
    arguments = (root, protocol.name, [path.name for path, _, _ in assets], revision, lock)
    kwargs = {"illustrative": options.illustrative}
    paused = execute(*arguments, max_new=1, **kwargs)
    assert paused["status"] == "PARTIAL"
    resume = execute(*arguments, **kwargs)
    assert resume["new_score_units"] == 17
    replay = execute(*arguments, **kwargs)
    assert replay["new_score_units"] == 0 and replay["report"] == resume["report"]

    def logical_bytes(path):
        return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())

    metrics = {
        "evaluator_peak": counters(),
        "fixture_setup_including_generation_s": setup,
        "preparation_s_by_cutoff": preparation,
        "preparation_total_s": sum(preparation),
        "prepared_bytes": logical_bytes(root / "projections"),
        "protocol_and_registry_bytes": logical_bytes(root / "protocols")
        + logical_bytes(root / "datasets"),
        "experiment_run_bytes": logical_bytes(root / "runs"),
        "report_bytes": logical_bytes(Path(resume["report"])),
        "generated_worlds_setup": 2,
        "worlds_regenerated_during_execution": 0,
    }
    if os.name != "nt":
        import resource

        metrics["peak_largest_worker_mib"] = (
            resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024
        )
    result = {
        "revision": revision,
        "tree": tree,
        "dependency_lock_sha256": lock,
        "access_mode": "trusted-illustrative" if options.illustrative else "linux-landlock",
        "protocol": protocol.name,
        "datasets": arguments[2],
        "partial": paused,
        "resume": resume,
        "replay": replay,
        "metrics": metrics,
    }
    report = read(resume["report"], "report")[0]
    write(output / "procedure_protocol.json", declaration())
    write(output / "dataset_declaration.json", assets[0][1])
    write(output / "procedure_report.json", report)
    write(output / "procedure_performance.json", result)
    print(canonical_json(result).decode())


if __name__ == "__main__":
    main()
