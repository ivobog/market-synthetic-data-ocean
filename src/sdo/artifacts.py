"""Private manifests and atomic publication of small fictional artifacts."""

import os
import re
from dataclasses import dataclass
from hashlib import file_digest, sha256
from pathlib import Path, PurePosixPath
from tempfile import mkdtemp

from ._contracts import canonical_json, digest, fields, hex_digest, integer, strict_json, text
from .identity import RunIdentity, new_invocation_id
from .rng import STREAM_VERSION, runtime_provenance

_MANIFEST = "run_manifest.json"
_PART = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*")
_RESERVED = re.compile(r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", re.IGNORECASE)
_ENV_FIELDS = {"python", "implementation", "numpy", "system", "machine", "byteorder"}


class ArtifactError(ValueError):
    """An artifact path, manifest or payload is inadmissible."""


def artifact_path(value):
    """Validate an unambiguous portable relative path even on a POSIX host."""
    if type(value) is not str:
        raise ArtifactError("Artifact path must be a string")
    parts = value.split("/")
    for part in parts:
        if (
            not _PART.fullmatch(part)
            or part.endswith(".")
            or _RESERVED.fullmatch(part.split(".", 1)[0])
        ):
            raise ArtifactError(f"Unsafe artifact path {value!r}")
    if parts[0].lower() == _MANIFEST:
        raise ArtifactError("Artifact path is reserved for the run manifest")
    return PurePosixPath(*parts)


def _check_paths(paths):
    entries = set()
    prefixes = {}
    for raw in paths:
        path = artifact_path(raw)
        if path in entries:
            raise ArtifactError(f"Duplicate artifact path {raw!r}")
        entries.add(path)
        for prefix in (*path.parents[:-1], path):
            other = prefixes.setdefault(prefix.as_posix().casefold(), prefix)
            if prefix != other:
                raise ArtifactError("Artifact paths collide under case-insensitive comparison")
    if any(parent in entries for path in entries for parent in path.parents):
        raise ArtifactError("An artifact path is both a file and a directory")


def _invocation(value):
    if type(value) is not str or not re.fullmatch(r"[0-9a-f]{32}", value):
        raise ArtifactError("Expected an invocation UUID in lowercase hex form")
    return value


@dataclass(frozen=True, slots=True)
class FileRecord:
    path: str
    size: int
    sha256: str

    def __post_init__(self):
        artifact_path(self.path)
        integer(self.size, "file size", 0)
        hex_digest(self.sha256)

    def as_dict(self):
        return {"path": self.path, "size": self.size, "sha256": self.sha256}


@dataclass(frozen=True, slots=True)
class RunManifest:
    """Evaluator-side manifest. Run IDs and config digests are private lineage."""

    identity: RunIdentity
    invocation_id: str
    status: str
    environment: tuple[tuple[str, str], ...]
    files: tuple[FileRecord, ...]

    def _payload(self):
        return {
            "schema_version": 1,
            "run_id": self.identity.run_id,
            **self.identity.as_dict(),
            "invocation_id": self.invocation_id,
            "status": self.status,
            "stream_version": STREAM_VERSION,
            "environment": dict(self.environment),
            "files": [entry.as_dict() for entry in self.files],
        }

    def canonical_bytes(self):
        payload = self._payload()
        return canonical_json({**payload, "manifest_sha256": digest(canonical_json(payload))})

    @classmethod
    def from_bytes(cls, payload):
        try:
            data = fields(
                strict_json(payload),
                {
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
                },
            )
            claimed = hex_digest(data.pop("manifest_sha256"))
            if claimed != digest(canonical_json(data)):
                raise ValueError("Manifest digest mismatch")
            integer(data["schema_version"], "schema_version", 1, 1)
            if data["stream_version"] != STREAM_VERSION or data["status"] not in (
                "incomplete",
                "complete",
            ):
                raise ValueError("Unsupported manifest convention")
            identity = RunIdentity(
                data["config_sha256"], data["generator_revision"], data["dependency_lock_sha256"]
            )
            if data["run_id"] != identity.run_id:
                raise ValueError("Run identity does not match manifest provenance")
            environment = tuple(
                sorted((k, text(v, k)) for k, v in fields(data["environment"], _ENV_FIELDS).items())
            )
            if type(data["files"]) is not list:
                raise ValueError("Manifest files must be a list")
            files = tuple(
                FileRecord(**fields(row, {"path", "size", "sha256"})) for row in data["files"]
            )
            _check_paths(record.path for record in files)
            if files != tuple(sorted(files, key=lambda record: record.path)):
                raise ValueError("Manifest paths must be sorted")
            return cls(
                identity, _invocation(data["invocation_id"]), data["status"], environment, files
            )
        except (TypeError, ValueError, AttributeError) as exc:
            raise ArtifactError(str(exc)) from exc


def _check_link(path):
    if path.is_symlink() or path.is_junction():
        raise ArtifactError("Artifact storage cannot contain symlinks or junctions")


def _directory(root):
    root = Path(root).absolute()
    for path in (root, *root.parents):
        _check_link(path)
    if not root.is_dir():
        raise ArtifactError("Artifact directory does not exist")
    return root


def _raise_walk_error(error):
    raise error


def _verify_files(root, entries, *, ignored=_MANIFEST):
    expected = {entry.path: entry for entry in entries}
    expected_dirs = {
        p.as_posix()
        for name in expected
        for p in PurePosixPath(name).parents
        if p != PurePosixPath(".")
    }
    found = set()
    for parent, dirs, names in os.walk(root, followlinks=False, onerror=_raise_walk_error):
        for dirname in dirs:
            folder = Path(parent, dirname)
            _check_link(folder)
            if folder.relative_to(root).as_posix() not in expected_dirs:
                raise ArtifactError("Unexpected artifact directory")
        for name in names:
            path = Path(parent, name)
            _check_link(path)
            relative = path.relative_to(root).as_posix()
            if not path.is_file():
                raise ArtifactError("Artifact contains a nonregular file")
            if relative == ignored:
                continue
            entry = expected.get(relative)
            if entry is None:
                raise ArtifactError(f"Unexpected artifact file {relative!r}")
            if path.stat().st_size != entry.size:
                raise ArtifactError(f"Artifact file size differs for {relative!r}")
            with path.open("rb") as stream:
                if file_digest(stream, "sha256").hexdigest() != entry.sha256:
                    raise ArtifactError(f"Artifact digest differs for {relative!r}")
            found.add(relative)
    if expected.keys() != found:
        raise ArtifactError("Artifact is missing a declared file")


def verify_artifact(directory, *, expected_identity=None):
    """Verify one complete, published artifact before it is consumed."""
    try:
        root = _directory(directory)
        source = root / _MANIFEST
        _check_link(source)
        if not source.is_file():
            raise ArtifactError("Run manifest is missing or nonregular")
        payload = source.read_bytes()
        manifest = RunManifest.from_bytes(payload)
        if manifest.canonical_bytes() != payload:
            raise ArtifactError("Run manifest is not in canonical serialized form")
        if manifest.status != "complete" or root.name != manifest.identity.run_id:
            raise ArtifactError("Artifact publication is incomplete")
        if expected_identity is not None and manifest.identity != expected_identity:
            raise ArtifactError("Artifact belongs to a different run")
        _verify_files(root, manifest.files)
        return manifest
    except OSError as exc:
        raise ArtifactError("Could not verify artifact files") from exc


def publish_artifact(root, identity, files, *, invocation_id=None):
    """Publish bytes by same-directory rename. A completed run is never overwritten."""
    try:
        parent = _directory(root)
        if not isinstance(identity, RunIdentity) or type(files) is not dict:
            raise ArtifactError("Publication requires a run identity and a file-to-bytes mapping")
        _check_paths(files)
        if any(type(payload) is not bytes for payload in files.values()):
            raise ArtifactError("Small artifact payloads must be bytes")
        invocation = new_invocation_id() if invocation_id is None else _invocation(invocation_id)
        target = parent / identity.run_id
        if os.path.lexists(target):
            raise ArtifactError("Run directory already exists")
        entries = tuple(
            FileRecord(name, len(data), digest(data)) for name, data in sorted(files.items())
        )
        environment = tuple(sorted(runtime_provenance().items()))
        stage = Path(mkdtemp(prefix=".sdo-incomplete-", dir=parent))
        manifest = stage / _MANIFEST
        manifest.write_bytes(
            RunManifest(identity, invocation, "incomplete", environment, entries).canonical_bytes()
        )
        for entry in entries:
            path = stage / artifact_path(entry.path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(files[entry.path])
        _verify_files(stage, entries)
        manifest.write_bytes(
            RunManifest(identity, invocation, "complete", environment, entries).canonical_bytes()
        )
        # On POSIX rename cannot replace a nonempty directory. A completed run
        # always contains its manifest, so concurrent publishers cannot erase it.
        if os.path.lexists(target):
            raise ArtifactError("Run directory already exists")
        stage.rename(target)
        return target
    except OSError as exc:
        raise ArtifactError("Could not publish artifact files") from exc


class StreamPublication:
    """Append canonical chunks in one local stage, sealing every opened file."""

    def __init__(self, root, identity):
        self.parent = _directory(root)
        self.identity = identity
        self.target = self.parent / identity.run_id
        if os.path.lexists(self.target):
            raise ArtifactError("Run directory already exists")
        self.invocation = new_invocation_id()
        self.environment = tuple(sorted(runtime_provenance().items()))
        self.stage = Path(mkdtemp(prefix=".sdo-incomplete-", dir=self.parent))
        self.entries = {}
        self.opened = {}
        self.manifest = self.stage / _MANIFEST
        self._manifest("incomplete")

    def _manifest(self, status):
        self.manifest.write_bytes(
            RunManifest(
                self.identity,
                self.invocation,
                status,
                self.environment,
                tuple(self.entries[key] for key in sorted(self.entries)),
            ).canonical_bytes()
        )

    def __enter__(self):
        return self

    def __exit__(self, *_):
        for name in tuple(self.opened):
            self.finish(name)

    def append(self, name, payload):
        if name not in self.opened:
            if name in self.entries:
                raise ArtifactError(f"Publication file is already sealed: {name!r}")
            path = self.stage / artifact_path(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            self.opened[name] = (path.open("xb"), sha256())
        output, checksum = self.opened[name]
        output.write(payload)
        checksum.update(payload)

    def finish(self, name):
        output, checksum = self.opened.pop(name)
        with output:
            size = output.tell()
        entry = FileRecord(name, size, checksum.hexdigest())
        self.entries[name] = entry
        return entry

    def write(self, name, payload):
        if name in self.opened:
            raise ArtifactError(f"Publication file is already open: {name!r}")
        self.append(name, payload)
        return self.finish(name)

    def publish(self):
        for name in tuple(self.opened):
            self.finish(name)
        _check_paths(self.entries)
        if os.path.lexists(self.target):
            raise ArtifactError("Run directory already exists")
        self._manifest("complete")
        try:
            self.stage.rename(self.target)
        except OSError as exc:
            self._manifest("incomplete")
            raise ArtifactError("Could not atomically publish the streamed run") from exc
        return self.target
