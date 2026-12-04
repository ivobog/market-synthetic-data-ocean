"""Real compatibility fixtures, causal publication and resealed corruptions."""

import csv
import io

import pytest
from compatibility_case import AFTER, BEFORE, PUBLIC, ROOT, generate_fixture

from sdo._contracts import canonical_json, digest, strict_json
from sdo.artifacts import ArtifactError, publish_artifact, verify_artifact
from sdo.compatibility.dataset import MANIFEST
from sdo.compatibility.verification import read_layout, verify_dataset
from sdo.public_data import json_rows, seal_manifest
from sdo.technical import Catalogue


@pytest.fixture(scope="module")
def package(tmp_path_factory):
    return generate_fixture(tmp_path_factory.mktemp("tvie_fixture")), Catalogue.load(
        ROOT / "contracts"
    )


def test_exact_adapter_and_causal_publication(package):
    dataset, catalogue = package
    manifest, shapes = verify_dataset(dataset, catalogue)
    assert len(manifest["snapshot_metadata"]) == 3
    assert len(strict_json((dataset / "coverage.json").read_bytes())["stock"]) == 113
    ids = [column["canonical_binding"] for column in catalogue.mappings["stock"]]

    def snapshot(day):
        base = dataset / f"snapshots/reference/{day}"
        assert shapes[f"snapshots/reference/{day}"]["stock"]["rows"] == 11
        assert shapes[f"snapshots/reference/{day}"]["etf"]["rows"] == 14
        rows = list(json_rows(base / "stock.jsonl"))
        return {
            row["identity"]: (row["context"], dict(zip(ids, row["fields"], strict=True)))
            for row in rows
        }

    before, boundary, after = (snapshot(day) for day in (BEFORE, PUBLIC, AFTER))
    ordinary = "listing:SYN000001:XNYS"
    assert before[ordinary][1]["current"][0] == "2020-12-31"
    assert boundary[ordinary][1]["current"][0] == after[ordinary][1]["current"][0] == "2021-03-31"
    assert boundary[ordinary][0]["quote"]["predates_latest_release"]
    assert not after[ordinary][0]["quote"]["predates_latest_release"]
    distressed = "listing:SYN000002:XNYS"
    assert boundary[distressed][1]["revenue_ttm"][2] == "TERMINAL_DISTRESS"
    missing = "listing:SYN000003:XNYS"
    assert boundary[missing][1]["revenue_ttm"][2] == "MISSING_CONSECUTIVE_QUARTERS"
    assert boundary[ordinary][1]["issue_isin"][0] is None
    assert boundary[ordinary][1]["equity_value"][0] > 0


def as_csv(rows):
    target = io.StringIO(newline="")
    csv.writer(target, lineterminator="\r\n").writerows(rows)
    return target.getvalue().encode()


def reseal(original, output, edit):
    identity = verify_artifact(original).identity
    manifest = strict_json((original / MANIFEST).read_bytes())
    files = {entry["path"]: (original / entry["path"]).read_bytes() for entry in manifest["files"]}
    edit(files)
    manifest["files"] = [
        {"path": name, "size": len(raw), "sha256": digest(raw)}
        for name, raw in sorted(files.items())
    ]
    manifest.pop("manifest_sha256")
    output.mkdir()
    files[MANIFEST] = seal_manifest(manifest)
    return publish_artifact(output, identity, files, invocation_id=manifest["dataset_id"])


@pytest.mark.parametrize(
    "mode",
    [
        "header",
        "width",
        "money",
        "share",
        "rate",
        "currency",
        "duplicate",
        "quote",
        "future",
        "forecast",
        "sector",
        "missing",
        "truth",
    ],
)
def test_resealed_corruptions_fail_independent_admission(package, tmp_path, mode):
    dataset, catalogue = package
    base = "snapshots/reference/" + PUBLIC
    name = base + "/stock.csv"
    native = base + "/stock.jsonl"

    def mutation(files):
        cells = list(csv.reader(io.StringIO(files[name].decode(), newline="")))
        rows = [strict_json(raw) for raw in files[native].splitlines()]
        by_field = {
            entry["canonical_binding"]: i for i, entry in enumerate(catalogue.mappings["stock"])
        }
        first = rows[0]["fields"]
        if mode == "header":
            cells[0][0], cells[0][1] = cells[0][1], cells[0][0]
        elif mode == "width":
            cells[1].append("0")
        elif mode in {"money", "share", "rate"}:
            key = {
                "money": "revenue_ttm",
                "share": "shares_outstanding",
                "rate": "operating_margin_ttm",
            }[mode]
            index = by_field[key]
            cells[1][index] = str(float(cells[1][index]) / 100)
        elif mode == "currency":
            cells[1][by_field["currency.revenue_ttm"]] = "EUR"
        elif mode == "duplicate":
            cells.append(cells[1])
            rows.append(rows[0])
        elif mode == "quote":
            rows[0]["context"]["quote"]["available_at"] = "2021-05-07T20:23:00Z"
        elif mode == "future":
            first[by_field["revenue_ttm"]][5] = "2021-05-14T20:30:00Z"
        elif mode == "forecast":
            first[by_field["sales_f"]][7] = ["2023-03-01"] * 4
        elif mode == "sector":
            cells[2][4] = "Real Estate Development"
            rows[1]["fields"][4][0] = "Real Estate Development"
        elif mode == "missing":
            cells[3][by_field["revenue_ttm"]] = "0"
        else:
            rows[0]["latent_market_belief"] = 1
        files[name] = as_csv(cells)
        files[native] = b"".join(canonical_json(row) + b"\n" for row in rows)

    with pytest.raises(ArtifactError):
        verify_dataset(reseal(dataset, tmp_path / "resealed", mutation), catalogue)


def test_physical_header_and_noncanonical_serialization(package):
    dataset, catalogue = package
    raw = (dataset / f"snapshots/reference/{PUBLIC}/stock.csv").read_bytes()
    assert len(read_layout(raw, catalogue.headers["stock"])) == 11
    with pytest.raises(ArtifactError, match="Noncanonical"):
        read_layout(raw.replace(b"\r\n", b"\n"), catalogue.headers["stock"])
