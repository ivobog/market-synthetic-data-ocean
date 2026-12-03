"""Core command registration, separate from the environment doctor."""

from pathlib import Path

from ._contracts import canonical_json, strict_json


def register(commands):
    def command(name, help):
        cmd = commands.add_parser(name, help=help)
        cmd.add_argument(
            "--contracts",
            type=Path,
            required=True,
            help="Directory with the approved compatibility CSV contracts",
        )
        return cmd

    for name, description in (
        ("generate", "Generate one fictional market dataset"),
        ("pair", "Generate a baseline and intervention with common background randomness"),
    ):
        cmd = command(name, description)
        cmd.add_argument("--config", type=Path, required=True)
        cmd.add_argument("--out", type=Path, required=True)
        cmd.add_argument("--revision", required=True, help="Full generating Git revision")
        cmd.add_argument("--lock", required=True, help="SHA-256 of the dependency lock")
        cmd.add_argument(
            "--history",
            choices=("latest", "observed", "full"),
            default="observed" if name == "pair" else "latest",
        )
        cmd.add_argument("--snapshots", choices=("latest", "all"), default="latest")
        cmd.add_argument(
            "--checkpoint-at", type=int, help="Interrupt and restore at this session cursor"
        )
    command("validate", "Validate exact files, seals and public schemas").add_argument(
        "run", type=Path
    )
    for name, description in (
        ("handoff", "Copy only verified public files to a separate access root"),
        ("adversarial", "Create a separate observation challenge and measure its response"),
    ):
        cmd = command(name, description)
        cmd.add_argument("run", type=Path)
        cmd.add_argument("--out", type=Path, required=True)
        if name == "adversarial":
            cmd.add_argument("--mutation", type=Path, required=True)
    cmd = command("freeze", "Freeze the fixed observable-only ranking at the chosen cutoff")
    cmd.add_argument("public", type=Path)
    cmd.add_argument("--out", type=Path, required=True)
    cmd.add_argument("--cutoff", required=True, help="UTC ISO timestamp")
    cmd.add_argument("--experiment", required=True)
    cmd.add_argument("--revision", required=True)
    cmd.add_argument("--lock", required=True)
    cmd.add_argument(
        "--illustrative-unrestricted",
        action="store_true",
        help="Allow a public-only fixture on an unqualified isolation platform",
    )
    cmd = command("evaluate", "Join already frozen predictions to private intervention truth")
    cmd.add_argument("predictions", type=Path)
    cmd.add_argument("run", type=Path)
    cmd = command("qualify", "Produce a scoped machine-readable qualification result")
    cmd.add_argument("run", type=Path)
    cmd.add_argument(
        "--profile", required=True, help="FIXTURE, ADVERSARIAL, MARKET-REF or MARKET-RICH"
    )
    cmd.add_argument("--pair", type=Path, nargs=2, metavar=("BASELINE", "TREATED"))
    cmd.add_argument("--repeat", type=Path)
    cmd.add_argument("--public", type=Path)
    cmd.add_argument("--predictions", type=Path)
    cmd.add_argument("--challenge", type=Path, action="append", default=[])
    cmd.add_argument("--workloads", type=Path, help="Raw exact-candidate Windows workload JSONL")
    cmd.add_argument("--out", type=Path, help="Write exclusively to a new result file")


def dispatch(options):
    from .adversarial import create_adversarial
    from .core import generate, handoff, load_request, paired, verify_run
    from .predictions import evaluate, freeze
    from .qualification import qualify
    from .technical import Catalogue

    catalogue = Catalogue.load(options.contracts)
    match options.command:
        case "generate" | "pair":
            config, scenario, shares = load_request(options.config.read_bytes())
            settings = {
                "history": options.history,
                "snapshots": options.snapshots,
                "revision": options.revision,
                "lock": options.lock,
                "shares": shares,
                "checkpoint_at": options.checkpoint_at,
            }
            if options.command == "generate":
                path = generate(config, options.out, catalogue, scenario=scenario, **settings)
                result = {"run": str(path)}
            else:
                experiment, baseline, treated = paired(
                    config, scenario, options.out, catalogue, **settings
                )
                result = {
                    "experiment_id": experiment,
                    "baseline": str(baseline),
                    "intervention": str(treated),
                }
        case "validate":
            manifest, dataset = verify_run(options.run, catalogue)
            result = {
                "run_id": manifest.identity.run_id,
                "dataset_id": dataset["dataset_id"],
                "verified": True,
            }
        case "handoff":
            result = {"public": str(handoff(options.run, options.out, catalogue))}
        case "adversarial":
            spec = strict_json(options.mutation.read_bytes())
            path, evidence = create_adversarial(options.run, options.out, catalogue, spec)
            result = {"run": str(path), "qualification": evidence["status"]}
        case "freeze":
            result = {
                "frozen": str(
                    freeze(
                        options.public,
                        options.out,
                        catalogue,
                        cutoff=options.cutoff,
                        experiment=options.experiment,
                        revision=options.revision,
                        lock=options.lock,
                        restricted=not options.illustrative_unrestricted,
                    )
                )
            }
        case "evaluate":
            result = evaluate(options.predictions, options.run)
        case "qualify":
            result = qualify(
                options.profile,
                options.run,
                catalogue,
                pair=options.pair,
                same_science=options.repeat,
                public=options.public,
                predictions=options.predictions,
                challenges=options.challenge,
                workloads=options.workloads,
            )
            if options.out is not None:
                with options.out.open("xb") as output:
                    output.write(canonical_json(result) + b"\n")
    print(canonical_json(result).decode("utf-8"))
    return 1 if options.command == "qualify" and not result["certified"] else 0
