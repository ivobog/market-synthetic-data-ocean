"""Exercise the core workflow from an installed offline wheel."""

import json
import sys
import tempfile
from pathlib import Path

from technical_case import config, shares

import sdo
from sdo.core import generate, handoff, verify_run
from sdo.scenario import Assignment, Scenario
from sdo.technical import Catalogue


def main():
    assert Path(sdo.__file__).is_relative_to(sys.prefix)
    market = config(11, 5)
    catalogue = Catalogue.load(Path(__file__).resolve().parents[1] / "contracts")
    onset = market.calendar().at(2).date.isoformat()
    scenario = Scenario(
        (
            Assignment(
                "demo", "scheduled-return", 1, "issuer", "issuer:SYN000005", onset, 2, 0.01, True
            ),
        )
    )
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        run = generate(
            market,
            root,
            catalogue,
            scenario=scenario,
            shares=shares(market),
            revision="1" * 40,
            lock="2" * 64,
            history="observed",
            checkpoint_at=3,
        )
        manifest, dataset = verify_run(run, catalogue)
        copy = handoff(run, root, catalogue)
        assert dataset["dataset_id"] == copy.name
        assert not (copy / "truth").exists()
        print(
            "CORE_WHEEL_SMOKE "
            + json.dumps(
                {
                    "dataset_files": len(dataset["files"]),
                    "completed_files": len(manifest.files),
                    "scenario": "scheduled-return-v1",
                    "public_only": True,
                    "checkpoint_roundtrip": True,
                },
                sort_keys=True,
            )
        )


if __name__ == "__main__":
    main()
