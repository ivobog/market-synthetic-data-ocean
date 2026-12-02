import csv
import json
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = (
    "VISION",
    "DESIGN",
    "MATHEMATICAL_REFERENCE",
    "DATA_CONTRACTS",
    "VALIDATION_SPECIFICATION",
    "IMPLEMENTATION_ROADMAP",
    "DECISION_REGISTER",
)
CONTRACTS = ("stock_headers", "etf_headers", "field_mapping")


def test_imported_files_match_approved_hashes():
    raw = (ROOT / "docs/PROVENANCE.json").read_bytes()
    provenance = json.loads(raw)
    assert provenance["schema_version"] == 1
    imported = {entry["destination"]: entry for entry in provenance["imports"]}
    assert set(imported) == {f"docs/SDO_{name}.md" for name in DOCS} | {
        f"contracts/tvie_{name}.csv" for name in CONTRACTS
    }
    for destination, entry in imported.items():
        assert sha256((ROOT / destination).read_bytes()).hexdigest() == entry["source_sha256"]
        assert entry["destination_sha256"] == entry["source_sha256"]


def test_header_order_and_field_catalogue():
    with (ROOT / "contracts/tvie_field_mapping.csv").open(encoding="utf-8", newline="") as csvfile:
        mapping = list(csv.DictReader(csvfile))
    assert len(mapping) == 133
    for kind, count in (("stock", 113), ("etf", 20)):
        path = ROOT / f"contracts/tvie_{kind}_headers.csv"
        with path.open(encoding="utf-8", newline="") as csvfile:
            (header,) = csv.reader(csvfile)
        entries = [
            (int(row["ordinal"]), row["physical_header"])
            for row in mapping
            if row["layout"] == kind
        ]
        assert len(set(header)) == len(header) == count
        assert entries == list(enumerate(header, start=1))
