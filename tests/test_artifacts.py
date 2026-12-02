import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from threading import Barrier

import pytest

from sdo.artifacts import (
    ArtifactError,
    RunManifest,
    artifact_path,
    publish_artifact,
    verify_artifact,
)
from sdo.identity import RunIdentity

IDENTITY = RunIdentity("a" * 64, "b" * 40, "c" * 64)
INPUT = {"native/fictional.jsonl": b'{"entity_id":"issuer:SYN1"}\n'}


def test_publication_separates_invocation_and_refuses_overwrite(tmp_path):
    output = publish_artifact(tmp_path, IDENTITY, INPUT)
    receipt = verify_artifact(output, expected_identity=IDENTITY)
    assert output.name == IDENTITY.run_id
    assert receipt.status == "complete"
    assert receipt.files[0].sha256 == sha256(next(iter(INPUT.values()))).hexdigest()
    assert receipt.files[0].size == len(next(iter(INPUT.values())))
    assert (output / "run_manifest.json").read_bytes() == receipt.canonical_bytes()
    assert set(json.loads(receipt.canonical_bytes())) == {
        "schema_version",
        "run_id",
        "config_sha256",
        "generator_revision",
        "dependency_lock_sha256",
        "invocation_id",
        "status",
        "stream_version",
        "environment",
        "files",
        "manifest_sha256",
    }
    with pytest.raises(ArtifactError, match="already exists"):
        publish_artifact(tmp_path, IDENTITY, {"replacement": b"invalid"})
    assert verify_artifact(output) == receipt
    repeated = tmp_path / "isolated-repeat"
    repeated.mkdir()
    later = verify_artifact(publish_artifact(repeated, IDENTITY, INPUT))
    assert later.identity == receipt.identity and later.invocation_id != receipt.invocation_id


@pytest.mark.parametrize(
    "path",
    [
        "/abs.txt",
        "../escape",
        "a/../escape",
        r"C:\file",
        "C:relative",
        r"\server\share",
        "//server/share",
        r"\\?\C:\stuff",
        "a//b",
        "a/.",
        "folder/",
        "NUL.txt",
        "COM1",
        "x/trailing.",
        "x/trailing ",
        "x/file:alt",
        "run_manifest.json",
        "a\0b",
    ],
)
def test_portable_path_rejections(path):
    with pytest.raises(ArtifactError):
        artifact_path(path)


@pytest.mark.parametrize(
    "files",
    [
        {"A/x": b"x", "a/y": b"y"},
        {"File": b"x", "file": b"y"},
        {"a": b"x", "a/b": b"y"},
    ],
)
def test_duplicate_aliases_and_file_dir_conflicts(tmp_path, files):
    with pytest.raises(ArtifactError):
        publish_artifact(tmp_path, IDENTITY, files)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "fault", ["missing", "different_size", "same_size", "unexpected", "empty_dir"]
)
def test_refuse_inadmissible_files(tmp_path, fault):
    output = publish_artifact(tmp_path, IDENTITY, INPUT)
    file = output / next(iter(INPUT))
    if fault == "missing":
        file.unlink()
    elif fault == "different_size":
        file.write_bytes(b"x")
    elif fault == "same_size":
        file.write_bytes(b"x" * file.stat().st_size)
    elif fault == "unexpected":
        (output / "extra.txt").write_bytes(b"x")
    else:
        (output / "unexpected").mkdir()
    with pytest.raises(ArtifactError):
        verify_artifact(output)


def _reseal(data):
    data.pop("manifest_sha256", None)

    def encode(obj):
        return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")

    return encode(data | {"manifest_sha256": sha256(encode(data)).hexdigest()})


def test_duplicate_bad_manifest_and_run_binding(tmp_path):
    output = publish_artifact(tmp_path, IDENTITY, INPUT)
    with pytest.raises(ArtifactError, match="different run"):
        verify_artifact(output, expected_identity=RunIdentity("1" * 64, "2" * 40, "3" * 64))
    path = output / "run_manifest.json"
    data = json.loads(path.read_bytes())
    for modified in (
        {"files": data["files"] * 2},
        {"schema_version": True},
        {"run_id": "0" * 64},
        {"environment": {}},
        {"private_seed": 42},
        {"files": [data["files"][0] | {"size": True}]},
    ):
        path.write_bytes(_reseal(data | modified))
        with pytest.raises(ArtifactError):
            verify_artifact(output)
    for invalid in (b"{", b'{"files":[],"files":[]}', b'{"size":NaN}'):
        path.write_bytes(invalid)
        with pytest.raises(ArtifactError):
            verify_artifact(output)
    path.write_bytes(json.dumps(data, indent=2).encode())
    with pytest.raises(ArtifactError, match="canonical serialized"):
        verify_artifact(output)
    data["manifest_sha256"] = "0" * 64
    path.write_bytes(json.dumps(data).encode())
    with pytest.raises(ArtifactError, match="digest"):
        verify_artifact(output)


def test_repeat_same_invocation_produces_canonical_manifest_bytes(tmp_path):
    roots = [tmp_path / name for name in ("first", "second")]
    for root in roots:
        root.mkdir()
    manifests = [
        publish_artifact(root, IDENTITY, INPUT, invocation_id="d" * 32) / "run_manifest.json"
        for root in roots
    ]
    assert manifests[0].read_bytes() == manifests[1].read_bytes()


def test_interrupted_publication_is_never_complete(tmp_path, monkeypatch):
    original = Path.write_bytes

    def fail_one_file(path, contents):
        if path.name == "fictional.jsonl":
            raise OSError("injected interruption")
        return original(path, contents)

    monkeypatch.setattr(Path, "write_bytes", fail_one_file)
    with pytest.raises(ArtifactError):
        publish_artifact(tmp_path, IDENTITY, INPUT)
    assert not (tmp_path / IDENTITY.run_id).exists()
    (stage,) = tmp_path.iterdir()
    manifest = RunManifest.from_bytes((stage / "run_manifest.json").read_bytes())
    assert manifest.status == "incomplete"
    with pytest.raises(ArtifactError, match="incomplete"):
        verify_artifact(stage)


def test_concurrent_publishers_leave_one_complete_artifact(tmp_path):
    gate = Barrier(2)

    def publish(data):
        gate.wait(timeout=10)
        try:
            return publish_artifact(tmp_path, IDENTITY, {"mock.txt": data})
        except ArtifactError:
            return None

    with ThreadPoolExecutor(max_workers=2) as workers:
        outcomes = list(workers.map(publish, [b"one", b"two"]))
    (winner,) = (outcome for outcome in outcomes if outcome is not None)
    assert verify_artifact(winner).status == "complete"
    assert (winner / "mock.txt").read_bytes() in {b"one", b"two"}


def test_symlink_or_windows_junction_cannot_escape(tmp_path):
    output = publish_artifact(tmp_path, IDENTITY, INPUT)
    outside = tmp_path / "outside"
    outside.mkdir()
    alias = output / "untrusted"
    if os.name == "nt":
        result = subprocess.run(
            ["cmd.exe", "/c", "mklink", "/J", str(alias), str(outside)], capture_output=True
        )
        assert result.returncode == 0, result.stderr
        assert alias.is_junction()
    else:
        alias.symlink_to(outside, target_is_directory=True)
    with pytest.raises(ArtifactError, match="symlinks or junctions"):
        verify_artifact(output)
    with pytest.raises(ArtifactError, match="symlinks or junctions"):
        publish_artifact(alias, IDENTITY, INPUT)
