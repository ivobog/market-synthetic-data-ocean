"""Compact, generated development worlds for the laboratory procedure."""

from datetime import timedelta
from hashlib import sha256
from time import perf_counter

from compatibility_case import LOCK, REVISION, ROOT, generate_fixture

from sdo._contracts import canonical_json, digest, strict_json
from sdo.compatibility.blinded import QualifiedCompatibility, handoff
from sdo.earnings.model import Mechanism
from sdo.lab.contracts import register_dataset, register_protocol
from sdo.lab.runner import prepare
from sdo.scenario import Assignment, Scenario

POSITIVE = "listing:SYN000001:XNYS"
NEGATIVE = "listing:SYN000002:XNYS"
METHODS = [
    {"id": "observed-close", "parameters": {}},
    {"id": "reported-revenue", "parameters": {}},
    {"id": "independent-random", "parameters": {"seed": 9035471}},
]


def declaration():
    return {
        "scope": "preregistered",
        "purpose": "procedure",
        "aim": "Verify ranking, freezing, ordered evaluator access, and shadow metrics.",
        "hypothesis": "Fixed controls exercise distinct alert and execution outcomes.",
        "models": ["F0"],
        "sampling_unit": "world",
        "eligible_population": "Every synthetic listing in each required observed snapshot.",
        "cohorts": {
            "development": "Two explicitly constructed demonstration worlds.",
            "validation": "None used.",
            "holdout": "None opened or designated.",
        },
        "candidate": "observed-close",
        "methods": METHODS,
        "evaluation": {
            "cutoff": "qualified-evaluation",
            "entry": "next-regular-open",
            "truth": "scenario",
            "positive_event": "positive-active",
            "top_k": 3,
            "early": 1,
            "late": 1,
            "forward": 2,
        },
        "acceptance": "Hand-reconstructible controls and negative challenges only.",
        "uncertainty": {
            "method": "paired-world-percentile",
            "confidence": 0.95,
            "draws": 300,
            "seed": 67498,
        },
        "replications": {"count": 2, "precision": "Workflow coverage only."},
        "limits": {
            "max_cutoffs": 8,
            "max_score_units": 24,
            "max_outcome_bytes": 2**24,
            "max_prediction_rows": 300,
            "max_alert_rows": 100,
        },
        "required_checks": ["PROJECTION", "NATIVE"],
        "conflicts": {
            "tuning": "No tuning or holdout use.",
            "multiplicity": "All fixture summaries are descriptive.",
            "exclusion": "Retain every listing and explicitly report missing support.",
        },
    }


def build(root, *, worlds=2, revision=REVISION, lock=LOCK, tree="c" * 40, preparation=None):
    laboratory = root / "laboratory"
    laboratory.mkdir(parents=True)
    definition = declaration()
    protocol = register_protocol(laboratory, definition, revision, lock)
    entries = []
    for world in range(worlds):
        native_assets = []
        source = root / f"source-{world}"
        source.mkdir()
        scenarios = Scenario(
            (
                Assignment(
                    "advance",
                    "scheduled-return",
                    1,
                    "issuer",
                    "issuer:SYN000001",
                    "2021-05-07",
                    1,
                    0.03,
                    True,
                ),
                Assignment(
                    "reversal",
                    "scheduled-return",
                    1,
                    "issuer",
                    "issuer:SYN000002",
                    "2021-05-07",
                    1,
                    -0.03,
                    True,
                ),
            )
        )
        diagnostic = generate_fixture(
            source / "diagnostic",
            observe=lambda books, engine, native, market, cutoff: native_assets.append(
                (native, market)
            ),
            revision=revision,
            lock=lock,
            world_id=f"world:SYNLAB{world}",
            market_seed=883310 + world,
            population=11,
            sessions=4,
            scenario=scenarios if world == 0 else None,
            mechanism=None if world == 0 else Mechanism.EFFICIENT,
        )
        native, market = native_assets[0]
        reference = QualifiedCompatibility.admit(diagnostic, ROOT / "contracts")
        projections, original_views = [], []
        for index in (0, 1, 3):
            cutoff = market.calendar().at(index).close_utc + timedelta(minutes=30)
            stamp = cutoff.isoformat().replace("+00:00", "Z")
            opaque = sha256(f"sdo06a-development-{world}-{index}".encode()).hexdigest()
            original = handoff(
                reference,
                ROOT / "contracts",
                source,
                treatment="reference",
                cutoff=stamp,
                dataset_id=opaque[:32],
                lineage_key=bytes.fromhex(opaque),
            )
            original_views.append(original)
            start = perf_counter()
            projection = prepare(laboratory, protocol.name, original, revision, lock)
            if preparation is not None:
                preparation.append(perf_counter() - start)
            projections.append(strict_json(canonical_json(projection)))
        spec = {
            "world": sha256(f"sdo06a-evaluator-{world}".encode()).hexdigest()[:32],
            "designation": "development",
            "model": market.experiment.model.id,
            "model_version": market.model_version,
            "generator_revision": revision,
            "generator_tree": tree,
            "lock": lock,
            "population": len(market.listings),
            "projections": projections,
            "outcomes": {
                "root": str(native),
                "manifest_sha256": digest((native / "run_manifest.json").read_bytes()),
            },
            "qualification": {
                "evidence_sha256": digest((native / "run_manifest.json").read_bytes()),
                "checks": {"PROJECTION": "PASS", "NATIVE": "PASS"},
            },
            "limitations": ["Generated development procedure only."],
        }
        asset = register_dataset(laboratory, spec, revision, lock)
        entries.append((asset, spec, original_views))
    return laboratory, protocol, entries
