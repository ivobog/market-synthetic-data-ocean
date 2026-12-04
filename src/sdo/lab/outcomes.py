"""Evaluator-only reconstruction from sealed native SDO sessions, bars and event records."""

import math
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from statistics import fmean

import numpy as np

from .._contracts import canonical_json, digest, strict_json
from ..artifacts import RunManifest, _directory, verify_artifact
from ..compatibility.blinded import _records, _sealed_bytes
from ..core import ATTRIBUTION, CONTEXT, EARNINGS_EVENTS, INTERVENTIONS
from ..market.records import BARS, SESSIONS
from ..market.spec import PRICE_BASIS, MarketConfig
from .contracts import clock, need


@dataclass(frozen=True, slots=True)
class Outcomes:
    sessions: dict
    bars: dict
    events: tuple
    native_world: str | None = None
    releases: dict = field(default_factory=dict)


def _truth(dataset, rules, max_bytes):
    path = _directory(dataset["outcomes"]["root"])
    manifest_path = path / "run_manifest.json"
    payload = manifest_path.read_bytes()
    need(digest(payload) == dataset["outcomes"]["manifest_sha256"], "Outcome manifest changed")
    expected = RunManifest.from_bytes(payload)
    need(sum(entry.size for entry in expected.files) <= max_bytes, "Outcome byte budget exceeded")
    verified = verify_artifact(path, expected_identity=expected.identity)
    need(verified == expected, "Outcome inventory changed")
    need(
        verified.identity.generator_revision == dataset["generator_revision"]
        and verified.identity.dependency_lock_sha256 == dataset["lock"],
        "Outcome generator or dependency provenance differs",
    )
    entries = {item.path: item for item in verified.files}

    def records(name):
        if name not in entries:
            return ()
        return _records(_sealed_bytes(path, entries[name]))

    context = strict_json(_sealed_bytes(path, entries[CONTEXT]))
    market = MarketConfig.from_json(canonical_json(context["market"]))
    need(
        market.experiment.model.id == dataset["model"]
        and market.model_version == dataset["model_version"]
        and len(market.listings) == dataset["population"],
        "Outcome model, version or population differs",
    )
    entities = {listing.entity_id for listing in market.listings}
    calendar = market.calendar()
    sessions = {}
    for row in records("public/" + SESSIONS):
        i = row["session_index"]
        native = calendar.at(i)
        need(
            row["world_id"] == market.world_id
            and i not in sessions
            and row["session_date"] == native.date.isoformat()
            and clock(row["open_utc"]) == native.open_utc
            and clock(row["close_utc"]) == native.close_utc,
            "Unexpected native outcome session",
        )
        sessions[i] = (row["session_date"], row["open_utc"], row["close_utc"])
    need(bool(sessions), "Missing native outcome sessions")
    bars = {}
    for row in records("public/" + BARS):
        i, listing = row["session_index"], row["listing_id"]
        slot = (listing, i)
        need(
            row["world_id"] == market.world_id
            and listing in entities
            and slot not in bars
            and i in sessions
            and row["session_date"] == sessions[i][0]
            and row["available_at"] == sessions[i][2]
            and row["basis_id"] == PRICE_BASIS
            and row["currency"] == "USD"
            and row["status"] == "AVAILABLE",
            "Unexpected native price lineage",
        )
        pair = row["open"], row["close"]
        need(
            all(type(x) is float and x > 0 and math.isfinite(x) for x in pair),
            "Invalid native executable prices",
        )
        bars[slot] = pair
    releases = {}
    if rules["truth"] == "scenario":
        positive_ids = rules.get("scenario_positive_ids")
        traces = {}
        for row in records(INTERVENTIONS):
            event = row["scenario_instance_id"]
            need(
                event not in traces and row["world_id"] == market.world_id,
                "Unexpected scenario identity",
            )
            traces[event] = row
        earliest = {}
        starts = set()
        for row in records(ATTRIBUTION):
            event, listing, i = row["event_id"], row["listing_id"], row["session_index"]
            trace = traces.get(event)
            need(
                trace is not None
                and row["world_id"] == market.world_id
                and listing in entities
                and trace["activation_status"] == "ACTIVATED"
                and trace["start_index"] <= i < trace["stop_index_exclusive"]
                and row["availability_phase"] == "REGULAR_SESSION_OPEN"
                and row["component_log_return"] == trace["parameters"]["daily_log_return"],
                "Unexpected scenario activation lineage",
            )
            k = (event, listing, i)
            need(k not in starts, "Duplicate intervention attribution")
            starts.add(k)
            if (
                i == trace["start_index"]
                and row["component_log_return"] > 0
                and i in sessions
                and (positive_ids is None or event in positive_ids)
            ):
                need(trace["actual_at"] == sessions[i][1], "Wrong scenario activation clock")
                earliest[event, listing] = i
        events = [(event, listing, i) for (event, listing), i in earliest.items()]
    else:
        need(EARNINGS_EVENTS in entries, "Missing qualified earnings event file")
        labels = None
        if rules["positive_event"] == "published-positive-eps":
            declared_info = dataset["outcomes"].get("information")
            need(declared_info is not None, "Missing evaluator-side published EPS evidence")
            evidence = _directory(declared_info["root"])
            need(
                digest((evidence / "run_manifest.json").read_bytes())
                == declared_info["manifest_sha256"],
                "Evaluator earnings evidence changed",
            )
            manifest = verify_artifact(evidence)
            need(
                len(manifest.files) == 1 and manifest.files[0].path == "published_eps_labels.json",
                "Unexpected evaluator earnings evidence",
            )
            public_eps = strict_json(_sealed_bytes(evidence, manifest.files[0]))
            need(
                all(
                    context["earnings_response"][k] == v
                    for k, v in public_eps["response_sources"].items()
                ),
                "Evaluator earnings source differs",
            )
            labels = public_eps["positive_public_eps"]
        events = []
        for row in records(EARNINGS_EVENTS):
            i, listing = row["index"], row["listing"]
            if i not in sessions or (
                row["status"] != "QUALIFIED" if labels is None else row["event_id"] not in labels
            ):
                continue
            need(
                listing in entities
                and row["first_session"] == sessions[i][0]
                and row["executable_at"] == sessions[i][1]
                and clock(row["release_public_at"]) < clock(sessions[i][1])
                and (
                    labels is not None
                    or type(row["observable_z"]) in {int, float}
                    and math.isfinite(row["observable_z"])
                ),
                "Unexpected qualified earnings activation",
            )
            if labels[row["event_id"]] if labels is not None else row["observable_z"] > 0:
                events.append((row["event_id"], listing, i))
                releases[row["event_id"], listing] = row["release_public_at"]
    need(
        len({(event, listing) for event, listing, _ in events}) == len(events),
        "Duplicate hidden outcome identity",
    )
    return Outcomes(sessions, bars, tuple(sorted(events)), market.world_id, releases)


def _fraction(n, d):
    return n / d if d else None


def _nearest_quantile(values, q):
    return sorted(values)[math.ceil(q * len(values)) - 1] if values else None


def _matching(events, entry, rules):
    candidates = [
        (abs(entry - i), i, key, listing)
        for key, listing, i in events
        if -rules["early"] <= entry - i <= rules["late"]
    ]
    if candidates:
        _, activation, key, listing = min(candidates)
        return key, listing, activation
    return None


def _forward(bars, listing, entry, horizon):
    if entry is None:
        return None
    if all((listing, slot) in bars for slot in range(entry, entry + horizon)):
        return math.log(bars[listing, entry + horizon - 1][1]) - math.log(bars[listing, entry][0])
    return None


def evaluate_world(truth, cutoffs, predictions, rules):
    """Count one first detection per event/listing and use strictly future executable returns."""
    grouped = defaultdict(list)
    releases = {key: clock(stamp) for key, stamp in truth.releases.items()}
    for event in truth.events:
        grouped[event[1]].append(event)
    ordered = sorted(truth.sessions, key=lambda i: truth.sessions[i][1])
    opening = [clock(truth.sessions[i][1]) for i in ordered]
    need(len(opening) == len(set(opening)), "Duplicate outcome opening clock")
    lookup = {truth.sessions[i][0]: i for i in ordered}
    positive_population = 0
    unknown_population = 0
    universe = 0
    covered = 0
    eligible_events = set()
    seen_events = set()
    results = []
    delay = []
    burden = []
    counts = Counter()
    extra = rules.get("extra_forwards", [])
    thresholds = rules.get("forward_thresholds", [])
    executable_counts = [Counter() for _ in thresholds]
    observed_cases = set()
    eligible_observed_cases = set()
    for cutoff in sorted(cutoffs):
        i = lookup.get(cutoff[:10])
        moment = clock(cutoff)
        need(
            i is not None and clock(truth.sessions[i][2]) < moment,
            "Invalid outcome comparison cutoff",
        )
        pos = bisect_right(opening, moment)
        entry = ordered[pos] if pos < len(ordered) and ordered[pos] == i + 1 else None
        roster = cutoffs[cutoff]
        matches = {}
        executable = {listing for listing in roster if (listing, entry) in truth.bars}
        for listing in roster:
            eligible = []
            if listing in executable:
                eligible = [
                    event
                    for event in grouped.get(listing, ())
                    if -rules["early"] <= entry - event[2] <= rules["late"]
                    and (event[:2] not in releases or releases[event[:2]] <= moment)
                ]
            if eligible:
                eligible_events.update(event[:2] for event in eligible)
                if rules.get("observable_close"):
                    eligible_observed_cases.update(
                        event[:2]
                        for event in eligible
                        if moment >= clock(truth.sessions[event[2]][2])
                    )
            if len(eligible) > 1:
                counts["OVERLAP"] += 1
            matches[listing] = _matching(eligible, entry, rules) if eligible else None
        positive_population += sum(match is not None for match in matches.values())
        universe += len(roster)
        unknown_population += len(roster) - len(executable)
        rows = predictions[cutoff]
        need(
            all(row["listing_id"] in roster for row in rows),
            "Prediction is outside eligible population",
        )
        covered += len(rows)
        alerts = rows[: rules["top_k"]]
        burden.append(len(alerts))
        alerted = {row["listing_id"] for row in alerts}
        for threshold, counter in zip(thresholds, executable_counts, strict=True):
            for row in rows:
                listing = row["listing_id"]
                value = _forward(truth.bars, listing, entry, threshold["sessions"])
                if value is None:
                    counter["eligible_censored"] += 1
                    counter["alert_censored"] += listing in alerted
                    continue
                positive = value > threshold["threshold"]
                counter["eligible_supported"] += 1
                counter["eligible_positive"] += positive
                if listing in alerted:
                    counter["alert_supported"] += 1
                    counter["true_positive"] += positive
        for row in alerts:
            listing = row["listing_id"]
            match = matches[listing]
            if listing not in executable:
                outcome = "UNASSESSABLE"
            elif match is not None and match[:2] in seen_events:
                outcome = "REPEATED"
            elif match is None:
                outcome = "FALSE"
            else:
                seen_events.add(match[:2])
                delta = entry - match[2]
                delay.append(delta)
                outcome = "EARLY" if delta < 0 else "LATE" if delta > 0 else "ON_TIME"
            counts[outcome] += 1
            result = {
                "listing_id": listing,
                "alert_time": row["alert_time"],
                "next_open": truth.sessions[entry][1] if entry is not None else None,
                "first_eligible_execution": (
                    truth.sessions[entry][1] if listing in executable else None
                ),
                "event_id": match[0] if match else None,
                "event_public_at": truth.releases.get(match[:2]) if match else None,
                "activation_open": truth.sessions[match[2]][1] if match else None,
                "detection": outcome,
                "delay_sessions": entry - match[2] if match else None,
                "entry_log_return": None,
                "forward_censor": "NO_QUALIFIED_NEXT_OPEN",
                "activation_open_gap_log_return": None,
                "activation_intraday_log_return": None,
            }
            if match:
                if rules.get("observable_close"):
                    first_close = truth.sessions[match[2]][2]
                    result["first_observable_close"] = first_close
                    if moment >= clock(first_close):
                        observed_cases.add(match[:2])
                activated = truth.bars.get((listing, match[2]))
                prior = truth.bars.get((listing, match[2] - 1))
                if activated:
                    result["activation_intraday_log_return"] = math.log(activated[1]) - math.log(
                        activated[0]
                    )
                    if prior:
                        result["activation_open_gap_log_return"] = math.log(
                            activated[0]
                        ) - math.log(prior[1])
            if entry is not None and listing not in executable:
                result["forward_censor"] = "NO_EXECUTABLE_LISTING_BAR"
            if listing in executable:
                result["forward_censor"] = "INCOMPLETE_FORWARD_WINDOW"
                value = _forward(truth.bars, listing, entry, rules["forward"])
                if value is not None:
                    result["entry_log_return"] = value
                    result["forward_censor"] = None
            if extra:
                result["additional_entry_log_returns"] = {
                    str(h): _forward(truth.bars, listing, entry, h) for h in extra
                }
            results.append(result)
    observed = [item["entry_log_return"] for item in results if item["forward_censor"] is None]
    count = len(results)
    unique = len(seen_events)
    result = {
        "eligible_stock_days": universe,
        "positive_stock_days": positive_population,
        "negative_stock_days": universe - positive_population - unknown_population,
        "unassessable_stock_days": unknown_population,
        "eligible_events": len(eligible_events),
        "alerts": count,
        "true_alerts": unique,
        "false_alerts": counts["FALSE"],
        "repeated_alerts": counts["REPEATED"],
        "unassessable_alerts": counts["UNASSESSABLE"],
        "missed_events": len(eligible_events) - unique,
        "precision_denominator": count - counts["UNASSESSABLE"],
        "precision": _fraction(unique, count - counts["UNASSESSABLE"]),
        "recall": _fraction(unique, len(eligible_events)),
        "coverage": _fraction(covered, universe),
        "covered_stock_days": covered,
        "false_per_stock_day": _fraction(counts["FALSE"], universe),
        "daily_alerts": burden,
        "daily_alert_mean": fmean(burden) if burden else None,
        "daily_alert_p50": _nearest_quantile(burden, 0.5),
        "daily_alert_p95": _nearest_quantile(burden, 0.95),
        "daily_alert_max": max(burden) if burden else None,
        "early": counts["EARLY"],
        "on_time": counts["ON_TIME"],
        "late": counts["LATE"],
        "delay_sessions": delay,
        "censored_forward": count - len(observed),
        "mean_entry_log_return": fmean(observed) if observed else None,
        "details": results,
    }
    if extra:
        additional = {}
        for horizon in extra:
            supported = [row["additional_entry_log_returns"][str(horizon)] for row in results]
            supported = [value for value in supported if value is not None]
            additional[str(horizon)] = {
                "supported": len(supported),
                "censored": count - len(supported),
                "mean_entry_log_return": fmean(supported) if supported else None,
            }
        result["additional_forwards"] = additional
        result["overlapping_stock_days"] = counts["OVERLAP"]
    if rules.get("observable_close"):
        result["observable_timing"] = {
            "by_activation": counts["EARLY"] + counts["ON_TIME"],
            "at_or_after_evidence": len(observed_cases),
            "eligible_after_evidence": len(eligible_observed_cases),
            "recall_after_evidence": _fraction(len(observed_cases), len(eligible_observed_cases)),
        }
    if thresholds:
        result["executable_opportunities"] = [
            threshold
            | dict(counter)
            | {
                "precision": _fraction(counter["true_positive"], counter["alert_supported"]),
                "recall": _fraction(counter["true_positive"], counter["eligible_positive"]),
                "false_alerts": counter["alert_supported"] - counter["true_positive"],
                "missed_cases": counter["eligible_positive"] - counter["true_positive"],
            }
            for threshold, counter in zip(thresholds, executable_counts, strict=True)
        ]
    return result


def paired_worlds(worlds, candidate, baseline, uncertainty):
    """Report paired world differences, excluding unsupported pairs per metric."""
    result = {}
    for metric in ("precision", "recall", "false_per_stock_day", "mean_entry_log_return"):
        paired = [
            world[candidate][metric] - world[baseline][metric]
            for world in worlds
            if world[candidate][metric] is not None and world[baseline][metric] is not None
        ]
        interval = None
        if len(paired) >= 2:
            rng = np.random.Generator(np.random.PCG64(uncertainty["seed"]))
            data = np.asarray(paired)
            sample = rng.integers(0, len(data), size=(uncertainty["draws"], len(data)))
            tail = (1 - uncertainty["confidence"]) / 2
            interval = np.quantile(data[sample].mean(axis=1), [tail, 1 - tail]).tolist()
        result[metric] = {
            "mean_paired_difference": fmean(paired) if paired else None,
            "interval": interval,
            "support_worlds": len(paired),
            "excluded_worlds": len(worlds) - len(paired),
        }
    return result
