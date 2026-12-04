"""Independent deterministic checks and scoped profile results."""

import math
import platform
from collections import Counter, defaultdict, deque
from itertools import groupby, zip_longest
from pathlib import Path
from statistics import median
from types import MappingProxyType

from ._contracts import canonical_json, digest, strict_json
from .adversarial import EVIDENCE, MUTATIONS
from .artifacts import ArtifactError, verify_artifact
from .core import ATTRIBUTION, CONTEXT, INTERVENTIONS, verify_run
from .identity import new_invocation_id
from .isolation import IsolationUnavailable
from .market.records import BARS, QUOTES, SESSIONS
from .market.spec import MarketConfig
from .predictions import evaluate, isolation_evidence
from .public_data import FUND_BARS, FUND_QUOTES, MEMBERS, OBS, REL, json_rows, verify_public
from .technical.inputs import parse_stamp

VERDICTS = {
    "PASS",
    "FAIL",
    "INCONCLUSIVE",
    "NOT_RUN",
    "NOT_APPLICABLE",
    "BLOCKED",
}
PROFILES = MappingProxyType(
    {
        "FIXTURE": (
            "Small deterministic core market fixtures",
            frozenset("C01 C02_HEADERS C04 C05 C06 C08 C10 C11 C13 C14 SMOKE".split()),
        ),
        "ADVERSARIAL": (
            "Scoped adversarial observable admission",
            frozenset("C04 C10 C14 SMOKE".split()),
        ),
        "MARKET-REF": (
            "F0 core synthetic market and technical scope",
            frozenset("C01 C02_HEADERS C04 C05 C06 C08 C10 C11 C13 C14 S01 WORKLOADS".split()),
        ),
        "MARKET-RICH": (
            "F4-R core synthetic market and technical scope",
            frozenset("C01 C02_HEADERS C04 C05 C06 C08 C10 C11 C13 C14 S02_S06 WORKLOADS".split()),
        ),
    }
)

PROFILE_REQUIREMENTS = MappingProxyType(
    {
        "FIXTURE": "C01 C02 C03 C04 C05 C06 C07 C08 C09 C10 C11 C12 C13 C14 SMOKE",
        "ADVERSARIAL": "C01 C02 C03 C04 C05 C06 C07 C08 C09 C10 C11 C12 C13 C14 SMOKE",
        "MARKET-REF": "C01 C04 C05 C06 C08 C09 C10 C11 C13 C14 S01 S07 S10 WORKLOADS",
        "MARKET-RICH": "C01 C04 C05 C06 C08 C09 C10 C11 C13 C14 S02_S06 S10 WORKLOADS",
        "FINANCE": "C01 C03 C07 C08 C09 C13 C14 S09 S10 WORKLOADS",
        "EARNINGS": "C01 C03 C04 C05 C06 C07 C08 C09 C10 C11 C12 C13 C14 S07 S08 S09 S10 WORKLOADS",
        "INTEGRATED-TVIE": (
            "C01 C02 C03 C04 C05 C06 C07 C08 C09 C10 C11 C12 C13 C14 "
            "S01 S02_S06 S07 S08 S09 S10 WORKLOADS"
        ),
        "INVEST-LAB": (
            "C01 C02 C03 C04 C05 C06 C07 C08 C09 C10 C11 C12 C13 C14 "
            "S01 S02_S06 S07 S08 S09 S10 WORKLOADS INVEST_LAB"
        ),
    }
)
INTEGRATED_SHARED_GATES = MappingProxyType({"C12": ("G2", "G3"), "C14": ("G1", "G5")})
CHECKS = MappingProxyType(
    {
        "C02": ("G1", "Exact compatibility and actual frozen TVIE consumption"),
        "C03": ("G2", "Independent journal, statements and disclosed financial values"),
        "C07": ("G2", "Independent historical, forecast and treated-price observations"),
        "C09": ("G3", "Causal schedule, report, consensus and observation clocks"),
        "C12": ("G3", "Event phases, signed contributions, overlap and risk attribution"),
        "S07": ("G4", "Frozen efficient null confirmation"),
        "S08": ("G4", "Frozen paired response confirmation"),
        "S09": ("G4", "Accepted actual and expected financial variability scope"),
        "C01": ("G1", "Strict public records and complete file seals"),
        "C02_HEADERS": ("G1", "Exact TVIE headers and scoped serialization"),
        "C02_TARGET": ("G5", "Actual isolated TVIE import and scoring"),
        "C04": ("G2", "Generated OHLC and volume domain"),
        "C05": ("G2", "Independent funds/weights/open phase and NAV reconciliation"),
        "C06": ("G2", "Integrated first-valid support and independent SMA20"),
        "C08": ("G3", "Checkpoint and fixed-origin payload continuation"),
        "C10": ("G3", "Independent activation/attribution and adversarial validation"),
        "C11": ("G3", "Paired actual state, restricted handoff and frozen prediction"),
        "C13": ("G5", "Repeat payloads and locked environments"),
        "C14": ("G1", "Completed run and dependency/path integrity limits"),
        "S01": ("G4", "Frozen F0 reference return mechanism"),
        "S02_S06": ("G4", "Frozen F4-R mechanism and cap review"),
        "S10": ("G4", "Full scientific mutation sensitivity"),
        "SMOKE": ("G5", "Core fixture generation through validation and handoff"),
        "WORKLOADS": ("G5", "Matched Windows workload budgets"),
        "FINANCIAL_CHAIN": ("G2", "Accounting and earnings-aware validation"),
        "INVEST_LAB": ("G6", "Full preregistered investment laboratory"),
    }
)
FILES = (
    "public/" + BARS,
    "public/" + FUND_BARS,
    "public/" + MEMBERS,
    "public/" + OBS,
    "public/" + REL,
    "truth/factor_contributions.jsonl",
    "truth/volatility_state.jsonl",
)


def require(condition, message):
    if not condition:
        raise ArtifactError(message)


def read(path):
    return strict_json(path.read_bytes())


def table(root, name):
    path = root / name
    return json_rows(path) if path.is_file() else iter(())


def grouped(root, name):
    for index, rows in groupby(table(root, name), key=lambda row: row["session_index"]):
        yield index, list(rows)


def check_schedule(treated):
    """Independently resolve membership and count scheduled, pending and censored instances."""
    root = Path(treated)
    config = read(root / CONTEXT)
    market = MarketConfig.from_json(canonical_json(config["market"]))
    calendar = market.calendar()
    rows = list(table(root, INTERVENTIONS))
    assignments = config["scenario"]["assignments"]
    by_id = {row["scenario_instance_id"]: row for row in rows}
    identifiers = {row["id"] for row in assignments}
    require(
        len(rows) == len(by_id) and by_id.keys() == identifiers, "Intervention identity mismatch"
    )
    expected = {}
    for rule in assignments:
        onset = calendar.on(rule["start"])
        remaining = market.stop_index - onset.index
        length = min(rule["duration"], max(0, remaining)) if rule["enabled"] else 0
        row = by_id[rule["id"]]
        targets = {
            listing.entity_id
            for listing in market.listings
            if rule["scope"] == "market" or rule["target"] in (listing.issuer_id, listing.sector_id)
        }
        activation = "ACTIVATED" if length else "PENDING" if rule["enabled"] else "DISABLED"
        censor = (
            ("RIGHT_CENSORED" if length < rule["duration"] else "NONE")
            if length
            else ("PENDING" if rule["enabled"] else "NONE")
        )
        require(
            targets
            and row["planned_at"] == onset.open_utc.isoformat().replace("+00:00", "Z")
            and row["actual_at"] == (row["planned_at"] if length else None)
            and row["activation_status"] == activation
            and row["censoring"] == censor
            and row["realized_sessions"] == length
            and row["scheduled_sessions"] == rule["duration"]
            and row["targets"] == {"id": rule["target"], "listing_count": len(targets)}
            and row["mechanism_id"] == rule["mechanism"]
            and row["mechanism_version"] == rule["version"]
            and row["start_index"] == onset.index,
            "Intervention lifecycle differs from schedule",
        )
        expected[rule["id"]] = (onset.index, length, targets, rule["log_return"])
    actual = Counter()
    means = defaultdict(lambda: defaultdict(float))
    last_index, seen = None, set()
    for row in table(root, ATTRIBUTION):
        key, index, listing = row["event_id"], row["session_index"], row["listing_id"]
        require(key in expected, "Unexpected attribution identity")
        onset, length, targets, value = expected[key]
        if index != last_index:
            require(last_index is None or index > last_index, "Out-of-order attribution")
            seen.clear()
            last_index = index
        require(
            (key, listing) not in seen
            and onset <= index < onset + length
            and listing in targets
            and row["component_log_return"] == value
            and row["session_date"] == calendar.at(index).date.isoformat()
            and row["active_kernel_id"] == key
            and row["state_effect"] is None,
            "Attributed activation or contribution differs from schedule",
        )
        seen.add((key, listing))
        actual[key] += 1
        means[key][index] += row["total_log_return"]
    for key, (_, length, targets, contribution) in expected.items():
        require(actual[key] == length * len(targets), "Missing schedule attribution")
        outcome = by_id[key]["outcome"]
        require(
            outcome["log_return"] is None
            if length == 0
            else math.isclose(
                outcome["log_return"],
                math.fsum(means[key].values()) / len(targets),
                rel_tol=1e-10,
                abs_tol=1e-10,
            ),
            "Realized outcome does not reconcile",
        )
        status = "NOT_RUN"
        if length == by_id[key]["scheduled_sessions"]:
            status = (
                ("PASS" if outcome["log_return"] * contribution > 0 else "FAIL")
                if (contribution != 0)
                else "NOT_APPLICABLE"
            )
        require(outcome["status"] == status, "Activation and realized outcome were conflated")
    return {
        "instances": len(rows),
        "attribution_rows": sum(actual.values()),
        "lifecycle": dict(Counter(row["activation_status"] for row in rows)),
        "outcomes": dict(Counter(row["outcome"]["status"] for row in rows)),
    }


def check_pair(baseline, treated):
    baseline, treated = Path(baseline), Path(treated)
    before, after = read(baseline / CONTEXT), read(treated / CONTEXT)
    require(
        all(before[key] == after[key] for key in ("market", "shares", "calendar", "history_scope")),
        "Pair does not share the same resolved market inputs",
    )
    require(
        before["branch"] != after["branch"] and not before["scenario"]["assignments"],
        "Pair branch identities are invalid",
    )
    schedules = check_schedule(treated)
    instances = list(table(treated, INTERVENTIONS))
    first = min(
        (row["start_index"] for row in instances if row["activation_status"] == "ACTIVATED"),
        default=10**9,
    )
    common, changed, untouched = Counter(), Counter(), Counter()
    for name in FILES:
        for a, b in zip_longest(table(baseline, name), table(treated, name)):
            if a is None or b is None:
                require(
                    name == "public/" + MEMBERS and (b or a)["session_index"] >= first,
                    "Unbalanced paired scientific history",
                )
                continue
            if (
                name == "public/" + MEMBERS
                and a["session_index"] >= first
                and b["session_index"] >= first
            ):
                continue
            if a["session_index"] < first or b["session_index"] < first:
                require(a == b, f"Paired prefix differs in {name}")
                common[name] += 1
            if name.endswith("volatility_state.jsonl"):
                require(a == b, "Background variance, regime or innovation changed")
            if name.endswith("factor_contributions.jsonl"):
                keys = (
                    "issuer_id session_index market sector issuer_residual drift overnight".split()
                )
                require(
                    all(a[key] == b[key] for key in keys), "Background market randomness changed"
                )
                if a["log_return"] != b["log_return"]:
                    changed["total_returns"] += 1
                else:
                    untouched["total_returns"] += 1
            if name == "public/" + BARS and a != b:
                changed["stock_bars"] += 1
            if name == "public/" + FUND_BARS and a != b:
                changed["fund_bars"] += 1
            if name in ("public/" + OBS, "public/" + REL) and a != b:
                changed[name] += 1
    attribution = iter(grouped(treated, ATTRIBUTION))
    current = next(attribution, None)
    checked = 0
    factors = "truth/factor_contributions.jsonl"
    for (index, base), (other, intervention) in zip(
        grouped(baseline, factors),
        grouped(treated, factors),
        strict=True,
    ):
        require(index == other, "Unaligned paired factor clocks")
        while current is not None and current[0] < index:
            current = next(attribution, None)
        by_issuer = defaultdict(list)
        if current is not None and current[0] == index:
            ids = {
                r["entity_id"]: r["issuer_id"]
                for r in table(treated, "public/native/universe.jsonl")
                if r["kind"] == "listing"
            }
            for record in current[1]:
                by_issuer[ids[record["listing_id"]]].append(record)
        for a, b in zip(base, intervention, strict=True):
            records = by_issuer.get(a["issuer_id"], [])
            expected = a["log_return"] + math.fsum(row["component_log_return"] for row in records)
            require(
                math.isclose(expected, b["log_return"], abs_tol=1e-14, rel_tol=1e-14),
                "Total return did not reconcile to background and active schedules",
            )
            for row in records:
                require(
                    row["background_log_return"] == a["log_return"]
                    and row["total_log_return"] == b["log_return"],
                    "Attribution return mismatch",
                )
            checked += len(records)
    require(common["public/" + BARS] > 0, "Paired test has no observable pre-activation prefix")
    if schedules["attribution_rows"] > 0:
        require(
            checked > 0 and changed["stock_bars"] > 0 and changed["total_returns"] > 0,
            "Paired artifact lacks demonstrated causal divergence",
        )
    return schedules | {
        "exact_pre_activation_records": dict(common),
        "post_activation_changes": dict(changed),
        "unchanged": dict(untouched),
        "reconciled_attribution_rows": checked,
    }


def check_portfolios(run):
    run = Path(run)
    root = run / "public"
    configuration = read(run / CONTEXT)
    share_inputs = {row["listing_id"]: row for row in configuration["shares"]}
    sectors = {
        row["entity_id"]: row["sector_id"]
        for row in table(root, "native/universe.jsonl")
        if row["kind"] == "listing"
    }
    bars = iter(grouped(root, BARS))
    members = iter(grouped(root, MEMBERS))
    next_members = next(members, None)
    prior_navs = {row["fund_id"]: row["nav"] for row in table(root, FUND_QUOTES)}
    sessions = {row["session_index"]: row for row in table(root, SESSIONS)}
    independent_size = 0
    count, previous_prices = 0, {row["listing_id"]: row["close"] for row in table(root, QUOTES)}
    for (index, stocks), (fund_index, funds) in zip(bars, grouped(root, FUND_BARS), strict=True):
        require(index == fund_index, "Stock and fund session population differs")
        closes = {row["listing_id"]: row for row in stocks}
        weights = defaultdict(list)
        if next_members is not None and next_members[0] == index:
            for row in next_members[1]:
                weights[row["portfolio_id"]].append(row)
            next_members = next(members, None)
        for fund in funds:
            if fund["status"] != "AVAILABLE":
                continue
            role = fund["fund_id"]
            constituents = weights[role]
            held = {row["listing_id"] for row in constituents}
            if role == "fund:IWM" and closes.keys() <= previous_prices.keys():
                anchors = parse_stamp(sessions[index]["open_utc"])
                require(
                    closes.keys() <= share_inputs.keys()
                    and all(parse_stamp(share_inputs[key]["known_at"]) < anchors for key in closes),
                    "IWM share inputs were not known before the regular open",
                )
                ranked = sorted(
                    closes,
                    key=lambda key: (previous_prices[key] * share_inputs[key]["shares"], key),
                )
                require(
                    held == set(ranked[: math.ceil(0.30 * len(ranked))]), "IWM ranking mismatch"
                )
                independent_size += 1
            if role != "fund:IWM":
                sector = "sector:XLK" if role == "fund:QQQ" else role.replace("fund:", "sector:")
                expected = (
                    set(closes)
                    if role == "fund:SPY"
                    else {key for key in closes if sectors[key] == sector}
                )
                require(held == expected, "Benchmarked members differ from declared sector role")
            require(
                bool(constituents)
                and math.isclose(math.fsum(x["weight"] for x in constituents), 1.0, abs_tol=1e-12),
                "Fund weights do not reconcile",
            )
            values = [[], [], [], []]
            for row in constituents:
                prior = row["previous_close"]
                listing = row["listing_id"]
                require(
                    row["weight"] > 0
                    and prior > 0
                    and row["known_at"] == sessions[index]["open_utc"],
                    "Weight or prior close violates the causal contract",
                )
                if listing in previous_prices:
                    require(prior == previous_prices[listing], "Fund prior close mismatch")
                for n, key in enumerate(("open", "high", "low", "close")):
                    values[n].append(row["weight"] * closes[listing][key] / prior)
            gross = math.fsum(values[3])
            require(
                math.isclose(gross - 1, fund["simple_return"], abs_tol=1e-10),
                "Fund return does not reconcile",
            )
            if role in prior_navs:
                prior_nav = prior_navs[role]
                require(
                    all(
                        math.isclose(prior_nav * math.fsum(value), fund[key], rel_tol=1e-10)
                        for value, key in zip(values, ("open", "high", "low", "close"), strict=True)
                    ),
                    "Fund OHLC/NAV does not reconcile",
                )
            require(
                fund["units"] == 1_000_000
                and fund["flow"] == 0
                and math.isclose(fund["nav"] * 1_000_000, fund["aum"], rel_tol=1e-10),
                "Fund AUM, units or flows do not reconcile",
            )
            count += 1
        prior_navs = {
            fund["fund_id"]: fund["nav"] for fund in funds if fund["status"] == "AVAILABLE"
        }
        previous_prices = {key: row["close"] for key, row in closes.items()}
    require(count > 0, "No qualified fund data for independent comparison")
    return {"reconstructed_fund_rows": count, "independent_iwm_rankings": independent_size}


def check_technical(run):
    root = Path(run) / "public"
    series = defaultdict(lambda: deque(maxlen=20))
    compared = masks = 0
    for (index, bars), (technical_index, observations) in zip(
        grouped(root, BARS), grouped(root, OBS), strict=True
    ):
        require(index == technical_index, "Technical clock does not match market clock")
        for bar in bars:
            series[bar["listing_id"]].append(bar["close"])
        for row in observations:
            if row["entity_id"] not in series or row["field_id"] != "sma20":
                continue
            prices = series[row["entity_id"]]
            if row["available_at"] is not None and len(prices) >= 20:
                require(
                    math.isclose(math.fsum(prices) / 20, row["value"], rel_tol=1e-10),
                    "SMA20 does not match the independent arithmetic mean",
                )
                compared += 1
            if row["valid_support"] < 20:
                require(row["status"] == "MISSING" and row["value"] is None, "SMA20 lookback leaks")
                masks += 1
    return {"independent_sma20": compared, "first_valid_masks": masks}


def check_repeat(first, repeated):
    first, repeated = Path(first), Path(repeated)
    original = verify_artifact(first)
    replica = verify_artifact(repeated)

    def names(artifact):
        return {
            e.path: e.sha256
            for e in artifact.files
            if (
                (e.path.startswith("public/") and not e.path.endswith("dataset_manifest.json"))
                or e.path in FILES
                or e.path in (ATTRIBUTION, INTERVENTIONS)
            )
        }

    require(names(original) == names(replica), "Scientific replay payload bytes differ")
    require(original.invocation_id != replica.invocation_id, "Invocations were not independent")
    return {"scientific_files": len(names(original)), "invocations": 2}


WORKLOAD_BUDGETS = {
    (100, 5): (1, 30, None, 500),
    (625, 30): (5, 30, 60, 500),
    (625, 250): (3, 180, None, 750),
    (1650, 30): (3, 180, None, 1024),
    (5000, 30): (3, 180, None, 1024),
}


def check_workloads(path, revision, model, lock):
    payload = Path(path).read_bytes()
    concordant = defaultdict(list)
    for line in payload.splitlines():
        row = strict_json(line)
        if row["model"] != model or row["pair"]:
            continue
        require(
            row["revision"] == revision
            and row["lock_sha256"] == lock
            and row["platform"] == "Windows",
            "Incompatible workload provenance",
        )
        require(
            row["complete_warmup_bars"] >= 273 and row["history"] == row["snapshots"] == "latest",
            "Incompatible workload scope",
        )
        key = row["listings"], row["sessions"]
        require(key in WORKLOAD_BUDGETS and len(row["branches"]) == 1, "Unknown workload")
        duration = row["branches"][0]["generate_compile_write_s"]
        peak = row["peak_mib"]
        require(
            all(type(v) in (float, int) and 0 < v and math.isfinite(v) for v in (duration, peak)),
            "Invalid engineering measurement",
        )
        concordant[key].append((duration, peak))
    cases = []
    for (n, span), (trials, time_limit, ceiling, ram) in WORKLOAD_BUDGETS.items():
        rows = concordant[n, span]
        times = [value[0] for value in rows]
        peaks = [value[1] for value in rows]
        status = "NOT_RUN"
        if len(rows) == trials:
            status = (
                "PASS"
                if (
                    median(times) <= time_limit
                    and max(peaks) <= ram
                    and (ceiling is None or max(times) <= ceiling)
                )
                else "FAIL"
            )
        cases.append({"listings": n, "sessions": span, "trials": len(rows), "status": status})
    statuses = {case["status"] for case in cases}
    overall = "FAIL" if "FAIL" in statuses else "NOT_RUN" if "NOT_RUN" in statuses else "PASS"
    return {"cases": cases, "sha256": digest(payload)}, overall


def qualify(
    profile,
    run,
    catalogue,
    *,
    pair=None,
    same_science=None,
    challenges=(),
    public=None,
    predictions=None,
    provenance=None,
    workloads=None,
):
    """Return a scoped result, preserving incomplete and unavailable required evidence."""
    if profile not in PROFILES:
        raise ArtifactError("Unknown qualification profile")
    scope, required = PROFILES[profile]
    manifest, dataset = verify_run(run, catalogue)
    root = Path(run)
    resolved = read(root / CONTEXT)
    model = resolved["market"]["experiment"]["model"]["id"]
    require(
        not (
            (profile == "MARKET-REF" and model != "F0")
            or (profile == "MARKET-RICH" and model != "F4-R")
        ),
        "Model/profile mismatch",
    )
    observed = {}

    def record(check, value, status="PASS", reason=None):
        if check not in CHECKS or status not in VERDICTS:
            raise ArtifactError("Unknown qualification check or verdict")
        observed[check] = (value, status, reason)

    record("C01", {"verified_public_files": len(dataset["files"])})
    record("C02_HEADERS", {"stock_columns": 113, "etf_columns": 20})
    record(
        "C04",
        {"bar_records": next(row["records"] for row in dataset["files"] if row["path"] == BARS)},
    )
    record("C05", check_portfolios(run))
    numeric = check_technical(run)
    record(
        "C06",
        numeric,
        "PASS" if all(numeric.values()) else "INCONCLUSIVE",
        None if all(numeric.values()) else "Requires first-valid and at least 20 visible prices",
    )
    record("C14", {"verified_private_and_public_files": len(manifest.files)})
    if same_science is not None:
        replay = check_repeat(run, same_science)
        checkpoint = (
            resolved["checkpoint_sha256"] or read(Path(same_science) / CONTEXT)["checkpoint_sha256"]
        )
        record("C08", replay, "PASS" if checkpoint else "INCONCLUSIVE")
        record("C13", replay)
    challenge_cases = {}
    for item in challenges:
        verify_artifact(item)
        evidence = read(Path(item) / EVIDENCE)
        key = evidence["mutation"]["mechanism"]
        require(key in MUTATIONS and key not in challenge_cases, "Unexpected challenge identity")
        challenge_cases[key] = evidence["status"]
    activation = check_pair(*pair) if pair is not None else None
    if activation is not None or challenge_cases:
        complete = set(challenge_cases) == set(MUTATIONS)
        failed = any(value != "PASS" for value in challenge_cases.values())
        status = (
            "FAIL"
            if failed
            else "PASS"
            if complete and (activation or profile == "ADVERSARIAL")
            else "INCONCLUSIVE"
        )
        record("C10", {"pair": activation, "adversarial_cases": challenge_cases}, status)
    if workloads is not None:
        details, verdict = check_workloads(
            workloads,
            manifest.identity.generator_revision,
            model,
            manifest.identity.dependency_lock_sha256,
        )
        record("WORKLOADS", details, verdict)
    if public is not None:
        handoff = verify_public(public, scan=False)
        bound = all(handoff[key] == dataset[key] for key in ("dataset_id", "manifest_sha256"))
        temporal = {
            "status": "PASS" if bound else "FAIL",
            "verified_dataset_sha256": dataset["manifest_sha256"],
            "handoff_dataset_sha256": handoff["manifest_sha256"],
            "scope": "relative session, anchors, availability and retained source clocks",
        }
        paired = {"status": "NOT_RUN"}
        if activation is not None:
            if Path(pair[1]).resolve() == root.resolve():
                verify_artifact(pair[0])
                paired = {"status": "PASS", "receipt": activation}
            else:
                paired = {
                    "status": "INCONCLUSIVE",
                    "reason": "Pair does not contain this treatment",
                }
        prediction = {"status": "NOT_RUN"}
        if predictions is not None and bound:
            truth = evaluate(predictions, run)
            restricted = (
                truth["prediction_count"] > 0 and truth["scoring_access"] == "linux-landlock"
            )
            prediction = {"status": "PASS" if restricted else "INCONCLUSIVE", "receipt": truth}
        try:
            isolation = {"status": "PASS", "receipt": isolation_evidence(public, run)}
        except IsolationUnavailable as exc:
            isolation = {"status": "BLOCKED", "reason": str(exc)}
        evidence = {
            "temporal_integrity": temporal,
            "paired_causality": paired,
            "process_isolation": isolation,
            "prediction_integrity": prediction,
        }
        statuses = {item["status"] for item in evidence.values()}
        verdict = (
            "BLOCKED"
            if "BLOCKED" in statuses
            else "FAIL"
            if "FAIL" in statuses
            else "PASS"
            if statuses == {"PASS"}
            else "INCONCLUSIVE"
        )
        record("C11", evidence, verdict, isolation.get("reason"))
        record("SMOKE", {"public_dataset": dataset["dataset_id"]}, "PASS" if bound else "FAIL")
    qualification = new_invocation_id()
    records = []
    for key, (gate, metric) in CHECKS.items():
        value, status, reason = observed.get(
            key, (None, "NOT_RUN", "Required evidence not supplied")
        )
        if key == "C02_TARGET":
            reason = "Target import and scoring remain assigned to SDO-04E"
        elif key == "INVEST_LAB":
            reason = "Full investment-laboratory qualification remains assigned to SDO-06A"
        elif key in {"S01", "S02_S06"}:
            reason = "Historical evidence awaits scoped applicability review"
        records.append(
            {
                "qualification_run_id": qualification,
                "profile_id": profile,
                "profile_version": 1,
                "scope_id": "sdo-03f-core-v1",
                "scope": scope,
                "purpose": scope,
                "generator_revision": manifest.identity.generator_revision,
                "config_digest": manifest.identity.config_sha256,
                "input_digests": [dataset["manifest_sha256"]],
                "dependency_lock": manifest.identity.dependency_lock_sha256,
                "platform": platform.system(),
                "model_family": model,
                "check_id": key,
                "gate_id": gate,
                "check_version": 1,
                "applicable": True,
                "required": key in required,
                "metric_definition": metric,
                "units": "typed receipt",
                "admissible_domain": None,
                "tolerance_or_margin": None,
                "reference_source": "SDO Validation Specification v1.0",
                "oracle_version": "sdo-core-deterministic-v1",
                "population": "named input dataset",
                "sampling_unit": "dataset",
                "seed_manifest": None,
                "replication_count": None,
                "support_count": None,
                "exclusion_reasons": [],
                "observed_value": value,
                "uncertainty_method": None,
                "interval": None,
                "mcse": None,
                "test_family": None,
                "status": status,
                "reason": reason,
                "evidence_path": Path(workloads).name if key == "WORKLOADS" and workloads else None,
                "evidence_digest": value["sha256"] if key == "WORKLOADS" and value else None,
                "reviewer": None,
            }
        )
    gates, certified = verdicts(records, empty="NOT_RUN")
    return {
        "profile_id": profile,
        "scope": scope,
        "gates": gates,
        "certified": certified,
        "results": records,
        "historical_evidence": provenance or [],
    }


def combined_verdict(statuses, *, empty="NOT_APPLICABLE"):
    """Return the worst supplied verdict in the established precedence."""
    statuses = set(statuses)
    require(statuses <= VERDICTS, "Invalid qualification verdict")
    precedence = ("FAIL", "BLOCKED", "INCONCLUSIVE", "NOT_RUN", "NOT_APPLICABLE")
    return next(
        (status for status in precedence if status in statuses), "PASS" if statuses else empty
    )


def verdicts(records, *, empty="NOT_APPLICABLE"):
    """Combine only the statuses of required checks, without scoring or promotion."""
    gates = {
        gate: combined_verdict(
            (row["status"] for row in records if row["gate_id"] == gate and row["required"]),
            empty=empty,
        )
        for gate in ("G1", "G2", "G3", "G4", "G5", "G6")
    }
    return gates, all(row["status"] == "PASS" for row in records if row["required"])


def integrated_results(profile, provenance, executed, *, previous=()):
    """Report deterministic evidence for its declared artifact and profile scope."""
    if profile not in PROFILE_REQUIREMENTS:
        raise ArtifactError("Unknown integrated qualification profile")
    required = set(PROFILE_REQUIREMENTS[profile].split())
    known = set(CHECKS) - {"C02_HEADERS", "C02_TARGET", "FINANCIAL_CHAIN"}
    if set(executed) - known:
        raise ArtifactError("Unknown integrated check")
    records = []
    run_id = new_invocation_id()
    for key in sorted(known):
        gate, definition = CHECKS[key]
        selected = key in required
        proof = executed.get(key) if selected else None
        status = proof["status"] if proof else "NOT_RUN" if selected else "NOT_APPLICABLE"
        require(status in VERDICTS, "Invalid qualification verdict")
        if proof and status == "PASS":
            require(
                proof.get("evidence_path")
                and proof.get("evidence_digest")
                and proof.get("oracle_version"),
                "A passing check requires bound independent evidence",
            )
        reason = (
            proof["reason"]
            if proof
            else "Required evidence is outstanding"
            if selected
            else "Outside the declared profile scope"
        )
        require(status == "PASS" or bool(reason), "Missing qualification reason")
        record = {
            "qualification_run_id": run_id,
            "profile_id": profile,
            "profile_version": 1,
            "purpose": provenance["purpose"],
            "scope": provenance["scope"],
            "generator_revision": provenance["generator_revision"],
            "generator_tree": provenance["generator_tree"],
            "qualification_revision": provenance["qualification_revision"],
            "qualification_tree": provenance["qualification_tree"],
            "config_digest": provenance["config_digest"],
            "input_digests": provenance["input_digests"],
            "dependency_lock": provenance["dependency_lock"],
            "platform": platform.platform(),
            "model_family": provenance["model_family"],
            "check_id": key,
            "check_version": 1,
            "applicable": selected,
            "required": selected,
            "metric_definition": definition,
            "units": (proof or {}).get("units", "typed receipt"),
            "admissible_domain": (proof or {}).get("domain", "declared fictional model"),
            "tolerance_or_margin": (proof or {}).get("tolerance"),
            "reference_source": "SDO Validation Specification v1.0 and accepted amendments",
            "oracle_version": (proof or {}).get("oracle_version"),
            "population": provenance["population"],
            "sampling_unit": "sealed artifact",
            "seed_manifest": None,
            "replication_count": None,
            "support_count": (proof or {}).get("support_count"),
            "exclusion_reasons": [],
            "observed_value": (proof or {}).get("observed"),
            "uncertainty_method": None,
            "interval": None,
            "mcse": None,
            "test_family": None,
            "status": status,
            "reason": reason,
            "evidence_path": (proof or {}).get("evidence_path"),
            "evidence_digest": (proof or {}).get("evidence_digest"),
            "reviewer": None,
        }
        records.extend(
            record | {"gate_id": applicable_gate}
            for applicable_gate in INTEGRATED_SHARED_GATES.get(key, (gate,))
        )
    gates, certified = verdicts(records)
    return {
        "profile_id": profile,
        "scope": provenance["scope"],
        "gates": gates,
        "certified": certified,
        "results": records,
        "historical_evidence": list(previous),
    }
