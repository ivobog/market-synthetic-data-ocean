"""Method-scoped immutable observations derived from a verified blinded view."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from types import MappingProxyType

from .._contracts import canonical_json, digest, fields, strict_json
from ..artifacts import ArtifactError, publish_artifact, verify_artifact
from ..calendar import CALENDAR_VERSION, CalendarSpec, SessionCalendar
from ..identity import RunIdentity
from ..lab.studies import STUDY_METHODS
from .blinded import _sealed_bytes, verify_view

PROJECTION = "research_inputs.json"
REPRESENTATION = "sdo-research-projection-v1"
METHOD_INPUTS = MappingProxyType(
    {
        "observed-close": ("close", 1),
        "reported-revenue": ("revenue_ttm", 1),
        "close-return-30": ("close", 30),
        **{method: (fields[0], 1) for method, fields in STUDY_METHODS.items()},
    }
)


@dataclass(frozen=True, slots=True)
class ResearchReceipt:
    """Evaluator-owned admission metadata. Keep the receipt in trusted custody."""

    projection_sha256: str
    source_view_sha256: str
    source_files: tuple
    validator_revision: str
    dependency_lock: str
    cutoff: str
    interval: tuple
    methods: tuple
    representation: str = REPRESENTATION


def _immutable(value):
    if type(value) is list:
        return tuple(_immutable(item) for item in value)
    return value


@dataclass(frozen=True, slots=True)
class ResearchView:
    """A qualified snapshot independent of subsequent changes to disk."""

    root: Path
    receipt: ResearchReceipt
    dataset_id: str
    sessions: tuple

    def inputs(self, method):
        if method not in self.receipt.methods:
            raise ArtifactError("Method is outside this admitted research scope")
        binding, count = METHOD_INPUTS[method]
        return tuple(
            (date, evaluation, data[binding]) for date, evaluation, data in self.sessions[-count:]
        )


def prepare_research(view, destination, methods, *, revision, lock, expected_view_sha256=None):
    """Verify the source once and publish only exact eligible method inputs."""
    methods = tuple(sorted(set(methods)))
    if not methods or any(method not in METHOD_INPUTS for method in methods):
        raise ArtifactError("Unknown or empty research scope")
    if any(method in STUDY_METHODS for method in methods):
        raise ArtifactError("Study methods require qualified native panel preparation")
    bindings = sorted({METHOD_INPUTS[method][0] for method in methods})
    window = max(METHOD_INPUTS[method][1] for method in methods)
    sessions = {}
    columns = {}

    def observe(snapshot, mapping, row):
        if not columns:
            columns.update((item["canonical_binding"], index) for index, item in enumerate(mapping))
        date = snapshot["date"]
        if date not in sessions:
            sessions[date] = [date, snapshot["evaluation"], {name: [] for name in bindings}]
            if len(sessions) > window:
                del sessions[next(iter(sessions))]
        for name in bindings:
            sessions[date][2][name].append([row["identity"], row["fields"][columns[name]]])

    manifest = verify_view(view, observe=observe)
    view_sha = manifest["manifest_sha256"]
    if expected_view_sha256 is not None and expected_view_sha256 != view_sha:
        raise ArtifactError("Changed source view identity")
    if len(sessions) != window:
        raise ArtifactError("Required historical research interval is unavailable")

    if window > 1:
        selected = manifest["sessions"][-window:]
        first, last = (date.fromisoformat(item["date"]) for item in (selected[0], selected[-1]))
        mic = selected[0]["mic"]
        calendar = SessionCalendar(CalendarSpec(mic, first, first, last, CALENDAR_VERSION))
        if any(
            row["mic"] != mic or row["date"] != calendar.at(index).date.isoformat()
            for index, row in enumerate(selected)
        ):
            raise ArtifactError("Historical window has a missing regular session")

    return _publish_research(
        destination, manifest, methods, list(sessions.values()), revision, lock
    )


def _publish_research(destination, manifest, methods, sessions, revision, lock):
    methods = tuple(methods)
    payload = canonical_json(
        {
            "representation": REPRESENTATION,
            "source_view_sha256": manifest["manifest_sha256"],
            "dataset_id": manifest["dataset_id"],
            "cutoff": manifest["cutoff"],
            "methods": methods,
            "sessions": sessions,
        }
    )
    compiled = digest(payload)
    receipt = ResearchReceipt(
        compiled,
        manifest["manifest_sha256"],
        tuple((row["path"], row["size"], row["sha256"]) for row in manifest["files"]),
        revision,
        lock,
        manifest["cutoff"],
        (sessions[0][0], sessions[-1][0]),
        methods,
    )
    return publish_artifact(
        destination, RunIdentity(compiled, revision, lock), {PROJECTION: payload}
    ), receipt


def _projection(root, expected_sha256):
    artifact = verify_artifact(root)
    if len(artifact.files) != 1 or artifact.files[0].path != PROJECTION:
        raise ArtifactError("Unexpected research projection files")
    entry = artifact.files[0]
    if artifact.identity.config_sha256 != expected_sha256 or entry.sha256 != expected_sha256:
        raise ArtifactError("Research projection differs from its trusted admission")
    data = strict_json(_sealed_bytes(Path(root), entry))
    fields(
        data,
        {"representation", "source_view_sha256", "dataset_id", "cutoff", "methods", "sessions"},
    )
    if data["representation"] != REPRESENTATION:
        raise ArtifactError("Incompatible research representation")
    return data, artifact.identity


def open_research(root, receipt, *, revision, lock, cutoff):
    """Reopen an evaluator-admitted projection by exact content and validator scope."""
    if (
        receipt.representation,
        receipt.validator_revision,
        receipt.dependency_lock,
        receipt.cutoff,
    ) != (REPRESENTATION, revision, lock, cutoff):
        raise ArtifactError("Research receipt scope, cutoff or validator no longer matches")
    data, identity = _projection(root, receipt.projection_sha256)
    dates = data["sessions"]
    if (identity.generator_revision, identity.dependency_lock_sha256) != (revision, lock) or (
        data["source_view_sha256"],
        data["cutoff"],
        tuple(data["methods"]),
        (dates[0][0], dates[-1][0]),
    ) != (receipt.source_view_sha256, receipt.cutoff, receipt.methods, receipt.interval):
        raise ArtifactError("Research projection does not match its admitted scope")
    sessions = tuple(
        (date, evaluated, MappingProxyType({k: _immutable(v) for k, v in rows.items()}))
        for date, evaluated, rows in dates
    )
    return ResearchView(Path(root).absolute(), receipt, data["dataset_id"], sessions)
