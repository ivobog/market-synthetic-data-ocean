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


@pytest.mark.parametrize(
    ("case", "binding", "message"),
    [
        ("tenfold", "revenue_ttm", "Inconsistent native revenue_ttm"),
        ("increase", "ebitda_ttm", "Inconsistent native ebitda_ttm"),
        ("increase", "operating_margin_ttm", "Inconsistent native operating_margin_ttm"),
        ("increase", "ni_0", "Inconsistent native ni_0"),
        ("growth", "sales_growth_ttm_yoy", "Inconsistent native sales_growth_ttm_yoy"),
        ("incomplete", "ebitda_ttm", "Inconsistent native ebitda_ttm"),
        ("foreign", "revenue_ttm", "Foreign issuer or world"),
        ("wrong_quarter", "revenue_ttm", "Incompatible historical lineage for revenue_ttm"),
        ("wrong_basis", "revenue_ttm", "Incompatible historical lineage for revenue_ttm"),
    ],
)
def test_resealed_historical_observations_reconcile_with_disclosed_reports(
    package, tmp_path, case, binding, message
):
    dataset, catalogue = package
    prefix = f"snapshots/reference/{PUBLIC}/stock"
    positions = {
        entry["canonical_binding"]: i for i, entry in enumerate(catalogue.mappings["stock"])
    }
    pos = positions[binding]

    def edit(files):
        cells = list(csv.reader(io.StringIO(files[prefix + ".csv"].decode(), newline="")))
        rows = [strict_json(raw) for raw in files[prefix + ".jsonl"].splitlines()]
        reports = [strict_json(raw) for raw in files["information/report.jsonl"].splitlines()]
        coverage = strict_json(files["coverage.json"])
        n = 2 if case == "incomplete" else 0
        item = rows[n]["fields"][pos]
        assert rows[n]["identity"] == f"listing:SYN{n + 1:06d}:XNYS"

        def populate(key, native, csv_value):
            index = positions[key]
            old = rows[n]["fields"][index]
            if old[0] is None:
                entry = coverage["stock"][key]
                mask = f"{old[1]}:{old[2]}"
                entry["counts"][mask] -= 1
                if not entry["counts"][mask]:
                    del entry["counts"][mask]
                entry["counts"]["AVAILABLE"] = entry["counts"].get("AVAILABLE", 0) + 1
                entry["populated_rows"] += 1
            rows[n]["fields"][index] = native
            cells[n + 1][index] = csv_value

        if case in {"growth", "incomplete"}:
            assert item[0] is None
            source_binding = "revenue_ttm" if case == "growth" else "cash"
            support = rows[n]["fields"][positions[source_binding]]
            new = [0, "AVAILABLE", "QUALIFIED", item[3], support[4], *support[5:]]
            populate(binding, new, "0")
            if case == "incomplete":
                currency = ["USD", "AVAILABLE", None, "ISO-4217", *new[4:]]
                populate("currency.ebitda_ttm", currency, "USD")
        elif case == "wrong_basis":
            item[4] = "incompatible-accounting-basis"
        elif case in {"foreign", "wrong_quarter"}:
            issuer, target = (
                ("issuer:SYN000002", "2020-04-01")
                if case == "foreign"
                else ("issuer:SYN000001", "2020-01-01")
            )
            wrong = next(
                report
                for report in reports
                if (report["issuer_id"], report["target"]) == (issuer, target)
            )
            assert wrong["record_id"] not in item[6] and wrong["public_at"] <= item[5]
            item[6][0] = wrong["record_id"]
        else:
            if case == "tenfold":
                assert item[0] == 239184 and cells[n + 1][pos] == "239184000"
                item[0] *= 10
            else:
                item[0] += 1
            scale = 100 if item[3] == "fraction" else 1000
            cells[n + 1][pos] = format(item[0] * scale, ".15g")
        files["coverage.json"] = canonical_json(coverage) + b"\n"
        files[prefix + ".csv"] = as_csv(cells)
        files[prefix + ".jsonl"] = b"".join(canonical_json(row) + b"\n" for row in rows)

    with pytest.raises(ArtifactError, match=message):
        verify_dataset(reseal(dataset, tmp_path / "resealed", edit), catalogue)
