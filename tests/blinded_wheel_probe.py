"""Exercise the cutoff admission installed from the wheel, without network."""

from pathlib import Path
from tempfile import TemporaryDirectory

from compatibility_case import ROOT, generate_fixture

from sdo.compatibility.blinded import QualifiedCompatibility, handoff, verify_view
from sdo.predictions import freeze_integrated, verify_integrated_predictions

with TemporaryDirectory() as directory:
    root = Path(directory)
    case = generate_fixture(root / "diagnostic")
    ref = QualifiedCompatibility.admit(case, ROOT / "contracts")
    view = handoff(
        ref, ROOT / "contracts", root, treatment="reference", cutoff="2021-05-07T20:30:00Z"
    )
    sealed = verify_view(view)
    prediction = freeze_integrated(
        view,
        root,
        experiment="c" * 32,
        method="observed-close",
        revision="a" * 40,
        lock="b" * 64,
        restricted=False,
    )
    protocol, rows = verify_integrated_predictions(prediction, view)
    assert protocol["dataset_sha256"] == sealed["manifest_sha256"] and len(rows) == 11
    print("SDO05A_BLINDED_WHEEL_SMOKE cutoff and frozen input digest verified")
