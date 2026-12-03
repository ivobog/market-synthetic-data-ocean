"""F01 regressions for sealed public relative observations and frozen scoring."""

from pathlib import Path
from shutil import copytree

import pytest
from technical_case import config, shares

from sdo._contracts import digest, strict_json
from sdo.artifacts import ArtifactError
from sdo.core import generate
from sdo.market.records import SESSIONS, canonical_line
from sdo.predictions import freeze, score_public, verify_predictions
from sdo.public_data import MANIFEST, OBS, REL, json_rows, seal_manifest, verify_public
from sdo.technical import Catalogue

CATALOGUE = Catalogue.load(Path(__file__).resolve().parents[1] / "contracts")
LINEAGE = {"revision": "a" * 40, "lock": "b" * 64}
EXPERIMENT = "c" * 32
EARLY = "2023-11-24"
FUND_CLOSE = EARLY + "T18:25:00Z"
LISTING = "listing:SYN000001:XNYS"


@pytest.fixture(scope="module")
def market_public(tmp_path_factory):
    root = tmp_path_factory.mktemp("f01")
    results = {}
    for history, horizon in (("observed", 23), ("latest", 2)):
        market = config(3, horizon, warmup=274)
        results[history] = (
            generate(
                market,
                root,
                CATALOGUE,
                shares=shares(market),
                history=history,
                **LINEAGE,
            )
            / "public"
        )
    return results


def reseal(public, table, transform):
    path = public / table
    rows = list(json_rows(path))
    changed = [transform(row) for row in rows]
    assert rows != changed
    output = b"".join(canonical_line(row) for row in changed)
    path.write_bytes(output)
    manifest_path = public / MANIFEST
    manifest = strict_json(manifest_path.read_bytes())
    manifest.pop("manifest_sha256")
    entry = next(item for item in manifest["files"] if item["path"] == table)
    entry.update(size=len(output), sha256=digest(output))
    manifest_path.write_bytes(seal_manifest(manifest))


def target(row, date=EARLY):
    return (
        row.get("entity_id"),
        row.get("benchmark_id"),
        row.get("field_id"),
        row["session_date"],
    ) == (
        LISTING,
        "fund:SPY",
        "stock_r1m",
        date,
    )


def freeze_at(public, output, cutoff):
    return freeze(
        public, output, CATALOGUE, cutoff=cutoff, experiment=EXPERIMENT, restricted=False, **LINEAGE
    )


def test_backdated_future_relative_refused_through_public_and_frozen_paths(market_public, tmp_path):
    source = market_public["observed"]
    clean = (source / MANIFEST).read_bytes()
    original = score_public(source, FUND_CLOSE, EXPERIMENT)
    altered = copytree(source, tmp_path / "backdated")
    reseal(
        altered,
        REL,
        lambda row: row | {"available_at": FUND_CLOSE} if target(row, "2023-11-28") else row,
    )
    with pytest.raises(ArtifactError, match="relative.*availability"):
        verify_public(altered, catalogue=CATALOGUE)
    with pytest.raises(ArtifactError, match="relative.*availability"):
        score_public(altered, FUND_CLOSE, EXPERIMENT)
    with pytest.raises(ArtifactError, match="relative.*availability"):
        freeze_at(altered, tmp_path, FUND_CLOSE)
    exact = freeze_at(source, tmp_path, FUND_CLOSE)
    assert verify_predictions(exact, source)[1] == original["predictions"]
    assert (source / MANIFEST).read_bytes() == clean


@pytest.mark.parametrize(
    ("change", "match"),
    [
        ({"available_at": None}, "availability"),
        ({"window_start_index": 1}, "anchor"),
        ({"calendar_version": "similar-looking-calendar"}, "calendar"),
        ({"available_at": EARLY + "T18:24:59.999999Z"}, "availability"),
    ],
)
def test_relative_metadata_is_admitted_only_with_qualified_time(
    market_public, tmp_path, change, match
):
    public = copytree(market_public["latest"], tmp_path / "challenge")
    reseal(public, REL, lambda row: row | change if target(row) else row)
    with pytest.raises(ArtifactError, match=match):
        verify_public(public, catalogue=CATALOGUE)
    with pytest.raises(ArtifactError, match=match):
        score_public(public, FUND_CLOSE, EXPERIMENT)


def test_available_relative_rejects_future_source_reference(market_public, tmp_path):
    public = copytree(market_public["latest"], tmp_path / "future-ref")

    def future_ref(row):
        if not target(row):
            return row
        refs = row["source_refs"][:]
        refs[0] = refs[0].rsplit("/", 1)[0] + "/2023-11-27"
        return row | {"source_refs": refs}

    reseal(public, REL, future_ref)
    with pytest.raises(ArtifactError, match="Future relative source reference"):
        verify_public(public, catalogue=CATALOGUE)
    with pytest.raises(ArtifactError, match="Future relative source reference"):
        score_public(public, FUND_CLOSE, EXPERIMENT)


def test_resealed_session_cannot_lower_the_actual_early_close(market_public, tmp_path):
    public = copytree(market_public["latest"], tmp_path / "false-close")
    reseal(public, SESSIONS, lambda row: row | {"close_utc": EARLY + "T17:00:00Z"})
    for admit in (
        lambda: verify_public(public, catalogue=CATALOGUE),
        lambda: score_public(public, FUND_CLOSE, EXPERIMENT),
    ):
        with pytest.raises(ArtifactError, match="calendar session or clock"):
            admit()


def test_early_close_availability_boundary_and_latest_only(market_public, tmp_path):
    public = market_public["latest"]
    verify_public(public, catalogue=CATALOGUE)
    row = next(row for row in json_rows(public / REL) if target(row))
    assert row["available_at"] == FUND_CLOSE
    assert {row["session_date"] for row in json_rows(public / OBS)} == {EARLY}
    assert row["window_start"] < EARLY
    for before in ("18:19:59.999999", "18:20:00", "18:24:59.999999"):
        assert not score_public(public, EARLY + "T" + before + "Z", EXPERIMENT)["predictions"]
    available = score_public(public, FUND_CLOSE, EXPERIMENT)["predictions"]
    frozen = freeze_at(public, tmp_path, FUND_CLOSE)
    assert len(available) == 3 and verify_predictions(frozen, public)[1] == available


def test_relative_respects_a_retained_start_close(market_public, tmp_path):
    public = copytree(market_public["observed"], tmp_path / "late-start")
    late = "2023-12-31T00:00:00Z"
    reseal(
        public,
        OBS,
        lambda row: (
            row | {"available_at": late, "observed_at": late}
            if row["entity_id"] == LISTING
            and row["field_id"] == "close"
            and row["session_index"] == 0
            else row
        ),
    )
    assert any(
        row["entity_id"] == LISTING
        and row["window_start_index"] == 0
        and row["field_id"] == "stock_r1m"
        and row["status"] == "AVAILABLE"
        for row in json_rows(public / REL)
    )
    with pytest.raises(ArtifactError, match="retained relative source availability"):
        verify_public(public, catalogue=CATALOGUE)
    with pytest.raises(ArtifactError, match="retained relative source availability"):
        score_public(public, late, EXPERIMENT)


def test_relative_respects_retained_source_delay(market_public, tmp_path):
    public = copytree(market_public["latest"], tmp_path / "late-fund")
    late = EARLY + "T19:00:00Z"
    later_publication = EARLY + "T19:05:00Z"
    reseal(
        public,
        OBS,
        lambda row: (
            row | {"available_at": late, "observed_at": late}
            if row["entity_id"] == "fund:SPY" and row["field_id"] == "stock_r1m"
            else row
        ),
    )
    with pytest.raises(ArtifactError, match="retained relative source availability"):
        verify_public(public, catalogue=CATALOGUE)
    with pytest.raises(ArtifactError, match="retained relative source availability"):
        score_public(public, FUND_CLOSE, EXPERIMENT)
    reseal(
        public,
        REL,
        lambda row: (
            row | {"available_at": later_publication}
            if row["benchmark_id"] == "fund:SPY" and row["field_id"] == "stock_r1m"
            else row
        ),
    )
    verify_public(public, catalogue=CATALOGUE)
    assert not score_public(public, late, EXPERIMENT)["predictions"]
    scored = score_public(public, later_publication, EXPERIMENT)["predictions"]
    assert len(scored) == 3
    frozen = freeze_at(public, tmp_path, later_publication)
    assert verify_predictions(frozen, public)[1] == scored
