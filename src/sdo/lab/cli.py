"""Local commands for immutable laboratory protocol and dataset artifacts."""

import subprocess
from pathlib import Path

from .._contracts import canonical_json, digest, strict_json
from .contracts import child, key, read, register_dataset, register_protocol
from .runner import execute, prepare


def register(commands):
    lab = commands.add_parser("lab", help="Run a frozen local experiment")
    lab.add_argument("workspace", type=Path, help="Evaluator-controlled workspace")
    lab.add_argument("--revision", help="Exact SDO execution revision")
    lab.add_argument("--lock", help="Exact dependency-lock SHA-256")
    stages = lab.add_subparsers(dest="lab_stage", required=True)
    for stage in ("freeze", "register"):
        command = stages.add_parser(stage)
        command.add_argument("declaration", type=Path)
    projection = stages.add_parser("prepare")
    projection.add_argument("protocol")
    projection.add_argument("view", type=Path)
    projection.add_argument("receipt", type=Path)
    run = stages.add_parser("run")
    run.add_argument("protocol")
    run.add_argument("datasets", nargs="+")
    run.add_argument("--max-new", type=int, help="Maximum new prediction units before returning")
    run.add_argument(
        "--illustrative", action="store_true", help="Trusted-process engineering scope"
    )
    report = stages.add_parser("report")
    report.add_argument("plan")
    report.add_argument("report_id")


def dispatch(args):
    stage = args.lab_stage
    if stage == "report":
        man = child(child(args.workspace, "runs") / key(args.plan)[:24], "reports") / key(
            args.report_id
        )
        body = read(man, "report")[0]
        from .contracts import need

        need(body["plan_id"] == args.plan, "Report does not belong to the specified plan")
        return body
    revision = (
        args.revision or subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    )
    lock = args.lock or digest(Path("uv.lock").read_bytes())
    key(revision, 40)
    key(lock)
    if stage in {"freeze", "register"}:
        args.workspace.mkdir(parents=True, exist_ok=True)
        declaration = strict_json(args.declaration.read_bytes())
        registrar = register_protocol if stage == "freeze" else register_dataset
        path = registrar(args.workspace, declaration, revision, lock)
        return {"artifact_id": path.name, "path": str(path)}
    if stage == "prepare":
        records = prepare(args.workspace, args.protocol, args.view, revision, lock)
        with args.receipt.open("xb") as output:
            output.write(canonical_json(records) + b"\n")
        return {"receipt": str(args.receipt), "projection": records["root"]}
    return execute(
        args.workspace,
        args.protocol,
        args.datasets,
        revision,
        lock,
        illustrative=args.illustrative,
        max_new=args.max_new,
    )
