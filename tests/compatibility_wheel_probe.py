"""Build and independently admit a tiny fictional compatibility artifact off-line."""

from pathlib import Path
from tempfile import TemporaryDirectory

from compatibility_case import ROOT, generate_fixture

from sdo.compatibility.verification import verify_dataset
from sdo.technical import Catalogue

with TemporaryDirectory() as output:
    run = generate_fixture(Path(output))
    manifest, shapes = verify_dataset(run, Catalogue.load(ROOT / "contracts"))
    assert len(manifest["snapshot_metadata"]) == len(shapes) == 3
    print("TVIE_COMPATIBILITY_WHEEL_SMOKE 113 stock fields, 20 ETF fields, three sessions")
