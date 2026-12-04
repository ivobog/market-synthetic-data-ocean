"""Allowlisted illustrative methods over prepared observable inputs."""

from pathlib import Path

from .._contracts import canonical_json, digest, fields, strict_json
from ..compatibility.research import METHOD_INPUTS, _projection
from ..finance.model import BASIS as ACCOUNTING_BASIS
from ..market.spec import PRICE_BASIS
from ..technical.inputs import parse_stamp
from .contracts import integer, need, opaque
from .studies import STUDY_METHODS, study_scores

KNOWN = {
    "observed-close": ("close", "USD/share", 1),
    "reported-revenue": ("revenue_ttm", "USD_thousands", 1),
    "close-return-30": ("close", "USD/share", 30),
    "independent-random": ("close", "USD/share", 1),
    "tvie-frozen": ("tvie_113_20", "mixed", 1),
    **{method: (field, unit, 1) for method, (field, unit, _) in STUDY_METHODS.items()},
}
TVIE_REVISION = "6b4bc94efd52fdb97d48d7337dbfa526272537aa"


def execution_sources():
    here = Path(__file__)
    sources = {
        "method_dispatch": here,
        "rankings": here.parents[1] / "predictions.py",
        "prepared_projection": here.parents[1] / "compatibility" / "research.py",
        "study_methods": here.with_name("studies.py"),
        "study_admission": here.with_name("study_admission.py"),
    }
    return {
        role: digest(path.read_text(encoding="utf-8").encode()) for role, path in sources.items()
    }


def describe(request):
    item = fields(request, {"id", "parameters"})
    method, parameters = item["id"], item["parameters"]
    need(
        type(method) is str and method in KNOWN,
        "Method is outside the installed observable allowlist",
    )
    field, unit, lookback = KNOWN[method]
    if method in {"independent-random", "a-random"}:
        fields(parameters, {"seed"})
        integer(parameters["seed"], 0, 2**128 - 1)
    else:
        fields(parameters, set())
    body = {
        "id": method,
        "parameters": parameters,
        "version": 1,
        "field": field,
        "unit": unit,
        "sessions": lookback,
        "basis": (
            STUDY_METHODS[method][2]
            if method in STUDY_METHODS
            else {"close": PRICE_BASIS, "revenue_ttm": ACCOUNTING_BASIS}.get(field)
        ),
        "cutoff": "qualified-evaluation",
        "tie": "ascending-listing-id",
        "baseline_revision": TVIE_REVISION if method == "tvie-frozen" else None,
    }
    return body | {"sha256": digest(canonical_json(body))}


def required_inputs(methods):
    return {
        "observed-close" if method["id"] == "independent-random" else method["id"]
        for method in methods
        if method["id"] != "tvie-frozen"
    }


def compatible_scope(view, method):
    need(
        describe({k: method[k] for k in ("id", "parameters")}) == method,
        "Changed method definition",
    )
    method_id = method["id"]
    native = "observed-close" if method_id == "independent-random" else method_id
    need(native in METHOD_INPUTS, "Actual frozen TVIE requires a separately qualified consumer")
    sessions = view.inputs(native)
    need(len(sessions) == method["sessions"], "Missing required observable interval")
    _validate_inputs(sessions, method)
    return native


def _validate_inputs(sessions, method):
    for _, evaluation, rows in sessions:
        cap = parse_stamp(evaluation)
        for _, cell in rows:
            if cell[1] == "AVAILABLE":
                need(
                    cell[3] == method["unit"]
                    and cell[4] == method["basis"]
                    and cell[5] is not None
                    and parse_stamp(cell[5]) <= cap,
                    "Incompatible observable unit, basis or clock",
                )


def _ranking(scored, method, cutoff):
    rows = scored["predictions"]
    if method["id"] == "independent-random":
        seed = method["parameters"]["seed"]
        rows = [
            row | {"signal": int(digest(canonical_json([seed, cutoff, row["listing_id"]])), 16)}
            for row in rows
        ]
        rows.sort(key=lambda row: (-row["signal"], row["listing_id"]))
    return [
        {
            "listing_id": row["listing_id"],
            "alert_time": row["alert_time"],
            "rank": rank,
            "signal": row["signal"],
            "observation_refs": row["observation_refs"],
        }
        for rank, row in enumerate(rows, 1)
    ]


def score(view, method, token):
    from ..predictions import _rank_integrated, score_integrated

    opaque(token)
    native = compatible_scope(view, method)
    if native in STUDY_METHODS:
        return _ranking(
            _rank_integrated(
                {
                    "dataset_id": view.dataset_id,
                    "cutoff": view.receipt.cutoff,
                    "manifest_sha256": view.receipt.source_view_sha256,
                },
                token,
                native,
                study_scores(view.inputs(native)[-1][2], method, view.receipt.cutoff),
                projection_sha256=view.receipt.projection_sha256,
            ),
            method,
            view.receipt.cutoff,
        )
    return _ranking(score_integrated(view, token, native), method, view.receipt.cutoff)


def score_worker(root, token, request_json, expected, *, rank_integrated, research_eligible):
    """Use the fixed ranking callables loaded before the worker's filesystem restriction."""
    opaque(token)
    method = describe(strict_json(request_json.encode("utf-8")))
    method_id = method["id"]
    native = "observed-close" if method_id == "independent-random" else method_id
    need(native in METHOD_INPUTS, "Method cannot run in this qualified worker")
    data, _ = _projection(root, expected)
    need(native in data["methods"], "Method is outside this admitted research scope")
    field, window = METHOD_INPUTS[native]
    sessions = [
        (date, evaluated, rows[field]) for date, evaluated, rows in data["sessions"][-window:]
    ]
    need(len(sessions) == window, "Missing method history")
    _validate_inputs(sessions, method)
    bound = {
        "dataset_id": data["dataset_id"],
        "manifest_sha256": data["source_view_sha256"],
        "cutoff": data["cutoff"],
    }
    rows = _ranking(
        rank_integrated(
            bound,
            token,
            native,
            study_scores(sessions[-1][2], method, data["cutoff"])
            if native in STUDY_METHODS
            else research_eligible(sessions),
            projection_sha256=expected,
        ),
        method,
        data["cutoff"],
    )
    return {
        "projection_sha256": expected,
        "method_sha256": method["sha256"],
        "cutoff": data["cutoff"],
        "rows": rows,
    }
