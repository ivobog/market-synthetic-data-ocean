"""Trusted preparation of cutoff-limited native panels for the two development studies."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
from math import isfinite
from pathlib import Path

from .._contracts import canonical_json, digest, strict_json
from ..artifacts import publish_artifact, verify_artifact
from ..compatibility.research import _publish_research
from ..core import ATTRIBUTION, CONTEXT, EARNINGS_EVENTS, INTERVENTIONS, verify_run
from ..earnings.admission import _read_table, _revision_delta
from ..finance.model import BASIS
from ..identity import RunIdentity
from ..information.artifacts import verify_information
from ..information.contracts import FORECAST_BASIS
from ..information.estimates import surprise
from ..market.records import BARS, SESSIONS
from ..market.spec import PRICE_BASIS, MarketConfig
from ..public_data import FUND_BARS
from ..technical.inputs import FUND_BASIS, RETURN_BASIS, stamp
from .contracts import clock, need
from .studies import A_FIELD, B_FIELD, LAGS, STUDY_METHODS, A, B


@dataclass(frozen=True, slots=True)
class MarketSource:
    root: Path
    config: MarketConfig
    context: dict
    manifest: dict
    identity: object
    manifest_sha256: str
    source_files: tuple


def _file_digest(path):
    with path.open("rb") as stream:
        from hashlib import file_digest

        return file_digest(stream, "sha256").hexdigest()


def market_source(path, manifest_sha256):
    root = Path(path)
    need(_file_digest(root / "run_manifest.json") == manifest_sha256, "Wrong native market source")
    native, manifest = verify_run(root, None, scan=False)
    context = strict_json((root / CONTEXT).read_bytes())
    return MarketSource(
        root,
        MarketConfig.from_json(canonical_json(context["market"])),
        context,
        manifest,
        native.identity,
        manifest_sha256,
        native.files,
    )


def evaluator_market(source, destination, kind):
    """Seal only the verified native records used by the evaluator."""
    selected = {CONTEXT, "public/" + BARS, "public/" + SESSIONS}
    selected.update({ATTRIBUTION, INTERVENTIONS} if kind == "A" else {EARNINGS_EVENTS})
    inventory = {item.path: item for item in source.source_files}
    payload = {}
    for name in sorted(selected & inventory.keys()):
        raw = (source.root / name).read_bytes()
        need(digest(raw) == inventory[name].sha256, "Evaluator market source changed")
        payload[name] = raw
    lineage = canonical_json(
        {
            "source_manifest_sha256": source.manifest_sha256,
            "files": {name: digest(raw) for name, raw in payload.items()},
        }
    )
    payload["study_source.json"] = lineage
    return publish_artifact(
        destination,
        RunIdentity(
            digest(lineage),
            source.identity.generator_revision,
            source.identity.dependency_lock_sha256,
        ),
        payload,
    )


def _entries(source, names):
    inventory = {row["path"]: row for row in source.manifest["files"]}
    return [inventory[name] for name in sorted(names)]


def _rows(root, entry):
    checksum = sha256()
    with (root / entry["path"]).open("rb") as stream:
        for line in stream:
            checksum.update(line)
            yield strict_json(line), digest(line)
    need(checksum.hexdigest() == entry["sha256"], "Native study bytes changed after admission")


def _cell(payload, when, refs, target, basis, reason=None):
    return [
        payload,
        "AVAILABLE" if reason is None else "MISSING",
        reason,
        "USD",
        basis,
        when,
        refs,
        target,
    ]


def _publish(destination, sources, name, source_sha, day, cutoff, records, revision, lock):
    methods, field = (A, A_FIELD) if name == "A" else (B, B_FIELD)
    identity = digest(canonical_json([source_sha, cutoff, field]))[:32]
    return _publish_research(
        destination,
        {"manifest_sha256": source_sha, "dataset_id": identity, "cutoff": cutoff, "files": sources},
        sorted(methods),
        [[day, cutoff, {field: records}]],
        revision,
        lock,
    )


def _market_days(source):
    calendar = source.config.calendar()
    expected = _entries(source, (SESSIONS,))[0]
    days = {}
    for row, _ in _rows(source.root / "public", expected):
        index = row["session_index"]
        session = calendar.at(index)
        need(
            index not in days
            and row["world_id"] == source.config.world_id
            and row["mic"] == session.mic
            and row["calendar_version"] == session.calendar_version
            and row["regular_session"] is True
            and row["session_date"] == session.date.isoformat()
            and row["open_utc"] == stamp(session.open_utc)
            and row["close_utc"] == stamp(session.close_utc),
            "Invalid native study session",
        )
        days[index] = session
    return days


def _market_prices(source, days, inventory, identities, fund=False):
    output = {}
    for row, lineage in _rows(source.root / "public", inventory):
        index = row["session_index"]
        session = days.get(index)
        entity = row.get("fund_id" if fund else "listing_id")
        if entity not in identities and fund:
            continue
        slot = (index, entity)
        need(
            session is not None
            and entity in identities
            and slot not in output
            and row["world_id"] == source.config.world_id
            and row["mic"] == session.mic
            and row["session_date"] == session.date.isoformat(),
            "Wrong native price identity",
        )
        status = row["status"]
        basis = FUND_BASIS if fund else PRICE_BASIS
        need(
            row["basis_id"] == basis
            and row["currency"] == "USD"
            and (not fund or row["return_basis"] == RETURN_BASIS),
            "Incompatible native price basis",
        )
        when = row["available_at"]
        if status == "AVAILABLE":
            price = row["close"]
            expected = session.close_utc + timedelta(minutes=25 if fund else 0)
            need(
                type(price) is float
                and isfinite(price)
                and price > 0
                and (not fund or price == row["nav"]),
                "Invalid native close",
            )
            need(when == stamp(expected), "Future or incompatible native price availability")
            output[slot] = (price, when, lineage)
        else:
            need(
                status == "MISSING" and row["close"] is None and when is None,
                "Invalid native price missingness",
            )
            output[slot] = None
    return output


def prepare_relative(source, destination, cutoffs, revision, lock):
    """Verify native sources once, then seal only fixed observable legs at each cutoff."""
    days = _market_days(source)
    listings = {
        row.entity_id: row.sector_id.replace("sector:", "fund:") for row in source.config.listings
    }
    inventory = _entries(source, (BARS, FUND_BARS, SESSIONS))
    by_path = {entry["path"]: entry for entry in inventory}
    stock = _market_prices(source, days, by_path[BARS], listings)
    funds = _market_prices(
        source, days, by_path[FUND_BARS], set(listings.values()) | {"fund:SPY"}, fund=True
    )
    source_sha = source.manifest["manifest_sha256"]
    basis = STUDY_METHODS[A[0]][2]
    results = []
    for index in cutoffs:
        need(
            all(j in days for j in range(index - 68, index + 1)), "Missing regular-session interval"
        )
        session = days[index]
        cutoff = stamp(session.close_utc + timedelta(minutes=30))
        day = session.date.isoformat()
        values = []
        for listing, sector in sorted(listings.items()):
            legs = [
                (
                    stock.get((index - lag, listing)),
                    funds.get((index - lag, sector)),
                    funds.get((index - lag, "fund:SPY")),
                )
                for lag in LAGS
            ]
            if any(item is None for group in legs for item in group):
                cell = _cell(None, None, [], day, basis, "PRICE_LEG_UNAVAILABLE")
            else:
                when = max(item[1] for group in legs for item in group)
                need(clock(when) <= clock(cutoff), "Future native study observation")
                lineage = digest(canonical_json([item[2] for group in legs for item in group]))
                cell = _cell(
                    [sector, "fund:SPY", [[item[0] for item in group] for group in legs]],
                    when,
                    [lineage],
                    day,
                    basis,
                )
            values.append([listing, cell])
        results.append(
            _publish(destination, inventory, "A", source_sha, day, cutoff, values, revision, lock)
        )
    return results


@dataclass(frozen=True, slots=True)
class InformationSource:
    manifest_sha256: str
    identity: object
    manifest: dict
    tables: dict


def information_source(path, expected_sha256, interval):
    root = Path(path)
    need(
        _file_digest(root / "run_manifest.json") == expected_sha256,
        "Wrong published information source",
    )
    identity = verify_artifact(root).identity
    manifest = verify_information(root / "public")
    files = {Path(item["path"]).stem: item for item in manifest["files"]}

    def load(kind, selected=None):
        if kind not in files:
            return {}
        item = files[kind]
        return _read_table(root / "public" / item["path"], item["sha256"], selected)

    first, last = interval
    releases = {
        ref: value
        for ref, value in load("release").items()
        if first <= value["first_affected_session"] <= last
    }
    need(bool(releases), "No published releases in the registered market interval")
    reports = {row["report_ref"] for row in releases.values()}
    guides = {ref for row in releases.values() for ref in row["guidance_refs"]}
    surprises = load("surprise", {ref for row in releases.values() for ref in row["surprise_refs"]})
    revisions = {ref: row for ref, row in load("revision").items() if row["guidance_ref"] in guides}
    tables = {
        "release": releases,
        "surprise": surprises,
        "report": load("report", reports),
        "guidance": load("guidance", guides),
        "revision": revisions,
        "consensus": load("consensus", {row["consensus_ref"] for row in surprises.values()}),
        "forecast": load(
            "forecast",
            {
                ref
                for row in revisions.values()
                for kind in ("forecast_refs", "previous_refs")
                for ref in row[kind]
            },
        ),
    }
    return InformationSource(expected_sha256, identity, manifest, tables)


def bind_information(source, info):
    verified = source.context["earnings_response"]
    need(
        verified["information_run_id"] == info.identity.run_id
        and verified["information_revision"] == info.identity.generator_revision
        and verified["information_lock"] == info.identity.dependency_lock_sha256
        and verified["public_payloads"]
        == [[ent["path"], ent["sha256"]] for ent in info.manifest["files"]],
        "Published information and market response provenance differ",
    )


def _earnings_fact(info, release, kind, metric, source, actual):
    facts = info.tables["surprise"]
    row = next(
        (
            facts[ref]
            for ref in release["surprise_refs"]
            if (facts[ref]["signal_kind"], facts[ref]["metric"]) == (kind, metric)
        ),
        None,
    )
    if row is None:
        return None, "SURPRISE_UNAVAILABLE", ()
    baseline = info.tables["consensus"][row["consensus_ref"]]
    unit = "USD_per_share" if metric == "basic_eps" else "USD_thousands"
    need(
        row["issuer_id"] == baseline["issuer_id"] == release["issuer_id"] == source["issuer_id"]
        and row["currency"] == baseline["currency"] == "USD"
        and row["target"] == baseline["target"] == source["target"]
        and row["unit"] == baseline["unit"] == unit
        and row["basis"] == baseline["basis"] == FORECAST_BASIS
        and source["basis"] == (BASIS if kind == "ACTUAL" else FORECAST_BASIS)
        and row["actual_ref"] == source["record_id"]
        and row["public_at"] == source["public_at"] == release["actual_at"]
        and baseline["strictly_earlier"] is True
        and baseline["cutoff"] == release["actual_at"],
        "Incompatible frozen earnings source, time, target or basis",
    )
    expected = surprise(actual, baseline, metric)
    need(
        all(row[key] == value for key, value in expected.items()),
        "Published surprise differs from sources",
    )
    if expected["raw"] is None or metric == "revenue" and expected["relative"] is None:
        return None, expected["denominator_status"], (row["record_id"], baseline["record_id"])
    return (actual, baseline["median"]), None, (row["record_id"], baseline["record_id"])


def _events(info, config, days):
    by_date = {day.date.isoformat(): idx for idx, day in days.items()}
    listings = {listing.issuer_id: listing.entity_id for listing in config.listings}
    revisions = {row["guidance_ref"]: row for row in info.tables["revision"].values()}
    result = []
    for release in info.tables["release"].values():
        index = by_date.get(release["first_affected_session"])
        if index is None:
            continue
        issuer = release["issuer_id"]
        need(
            issuer in listings
            and release["world_id"] == config.world_id
            and release["executable_not_before"] == stamp(days[index].open_utc)
            and clock(release["actual_at"]) < days[index].open_utc,
            "Published release does not bind the market session",
        )
        report = info.tables["report"][release["report_ref"]]
        eps, reason, refs = _earnings_fact(
            info, release, "ACTUAL", "basic_eps", report, report["basic_eps"]
        )
        revenue, revenue_reason, revenue_refs = _earnings_fact(
            info, release, "ACTUAL", "revenue", report, report["income"]["revenue"]
        )
        guidance, guide_reason, guide_refs, revision = None, "GUIDANCE_UNAVAILABLE", (), None
        if release["guidance_refs"]:
            guide = info.tables["guidance"][release["guidance_refs"][0]]
            guidance, guide_reason, guide_refs = _earnings_fact(
                info, release, "GUIDANCE", "basic_eps", guide, guide["basic_eps"][1]
            )
            if guidance is not None:
                guidance = (guide["basic_eps"], guidance[1], guide["target"])
                revision = revisions.get(guide["record_id"])
                if revision is not None:
                    need(
                        revision["issuer_id"] == issuer
                        and revision["target"] == guide["target"]
                        and revision["basis"] == FORECAST_BASIS
                        and clock(revision["public_at"]) > clock(guide["public_at"]),
                        "Incompatible matched revision",
                    )
                    _revision_delta(revision, guide, info.tables["forecast"])
        result.append(
            (
                index,
                listings[issuer],
                release,
                eps,
                reason,
                revenue,
                revenue_reason,
                guidance,
                guide_reason,
                revision,
                (release["record_id"], report["record_id"], *refs, *revenue_refs, *guide_refs),
            )
        )
    return result


def prepare_earnings(source, info, destination, cutoffs, revision, lock):
    """Admit as-published release facts without emitting latent scores or source tapes."""
    bind_information(source, info)
    days = _market_days(source)
    events = sorted(
        _events(info, source.config, days),
        key=lambda row: (row[2]["actual_at"], row[2]["record_id"]),
    )
    listings = sorted(row.entity_id for row in source.config.listings)
    basis = STUDY_METHODS[B[0]][2]
    results, coverage = [], []
    for index in cutoffs:
        session = days[index]
        cutoff = stamp(session.close_utc + timedelta(minutes=30))
        day = session.date.isoformat()
        selected = {
            row[1]: row
            for row in events
            if 0 <= index + 1 - row[0] <= 2 and row[2]["actual_at"] <= cutoff
        }
        values = []
        counts = defaultdict(int)
        for listing in listings:
            event = selected.get(listing)
            if event is None or event[3] is None:
                reason = event[4] if event else "NO_ELIGIBLE_RELEASE"
                cell = _cell(None, None, [], day, basis, reason)
                counts[reason] += 1
            else:
                _, _, release, eps, _, revenue, rev_reason, guide, guide_reason, rev, refs = event
                components = None
                when = release["actual_at"]
                if rev is not None and rev["public_at"] <= cutoff:
                    components = (
                        rev["eps_median_before"],
                        rev["eps_median_after"],
                        rev["public_at"],
                    )
                    refs = (*refs, rev["record_id"])
                    when = rev["public_at"]
                counts["EPS_AVAILABLE"] += 1
                counts["REVENUE_AVAILABLE" if revenue else f"REVENUE_{rev_reason}"] += 1
                counts["GUIDANCE_AVAILABLE" if guide else f"GUIDANCE_{guide_reason}"] += 1
                counts[
                    "REVISION_AVAILABLE" if components else "REVISION_NOT_AVAILABLE_BY_CUTOFF"
                ] += 1
                cell = _cell(
                    [
                        *eps,
                        revenue,
                        guide,
                        components,
                        [
                            release["target"],
                            release["actual_at"],
                            release["executable_not_before"],
                            release["phase"],
                            rev_reason,
                            guide_reason,
                        ],
                    ],
                    when,
                    [digest(canonical_json(refs))],
                    day,
                    basis,
                )
            values.append([listing, cell])
        coverage.append({"cutoff": cutoff, "status_counts": dict(counts)})
        results.append(
            _publish(
                destination,
                info.manifest["files"],
                "B",
                info.manifest_sha256,
                day,
                cutoff,
                values,
                revision,
                lock,
            )
        )
    return results, coverage


def earnings_labels(source, info):
    """Independently recover positive EPS releases from the sealed evaluator-side source."""
    bind_information(source, info)
    return {
        row[2]["record_id"]: row[3][0] > row[3][1]
        for row in _events(info, source.config, _market_days(source))
        if row[3] is not None
    }


def evaluator_earnings(source, info, destination, revision, lock):
    body = canonical_json(
        {
            "response_sources": {
                field: source.context["earnings_response"][field]
                for field in (
                    "information_run_id",
                    "information_revision",
                    "information_lock",
                    "public_payloads",
                )
            },
            "source_manifest_sha256": info.manifest_sha256,
            "positive_public_eps": earnings_labels(source, info),
        }
    )
    return publish_artifact(
        destination, RunIdentity(digest(body), revision, lock), {"published_eps_labels.json": body}
    )
