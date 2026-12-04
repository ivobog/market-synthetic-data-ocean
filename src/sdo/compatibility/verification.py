"""Public compatibility admission and an independent native-to-CSV reconciliation."""

import csv
import io
import math
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from functools import cache
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

from .._contracts import digest, fields, hex_digest, strict_json
from ..artifacts import ArtifactError, _check_paths, verify_artifact
from ..calendar import CALENDAR_VERSION, FIRST_DATE, LAST_DATE, CalendarSpec, SessionCalendar
from ..finance.model import BASIS, time_from_record
from ..information.artifacts import validate_public_record
from ..market.records import BARS
from ..public_data import FUND_BARS, json_rows, safe_text, seal_manifest, validate_row
from ..technical.compatibility import HASHES
from .dataset import CONTRACT, INFORMATION_KINDS, LAYOUTS, MANIFEST

# Independent of adapter dispatch. The decimal representation is compared at 15 digits,
# including a small additional relative bound for binary/decimal rounding at ties.
ROUNDTRIP = Decimal("6e-15")
SCALE_1000 = frozenset(
    (
        "USD_thousands",
        "thousand_shares",
    )
)
RATE = frozenset(("decimal", "fraction"))
NATIVE_TECH = frozenset(("synthetic_unadjusted_usd_v1", "synthetic_equal_weight_proxy_nav_usd_v1"))
FINANCE_FIELDS = frozenset(
    "operating_margin_ttm fcf_margin_ttm sales_growth_ttm_yoy revenue_ttm net_debt ebitda_ttm "
    "provider_net_debt_ebitda sales_0 margin_0 ni_0 sales_f ni_f sales_fq ni_fq earnings_yield_ttm "
    "fcf_ttm equity_value ebitda_growth_ttm fcf_growth_ttm enterprise_value ebitda_ntm "
    "forward_ev_ebitda forward_ev_sales shares_outstanding cash_dividends_ttm dividend_yield "
    "ni_ttm total_equity interest_coverage earnings_date analyst_eps_f "
    "dividend_payout gross assets "
    "cfo capex cash annual current".split()
)
EXPECTED_ROLES = frozenset("XLK XLF XLE XLV XLI XLY XLP XLC XLB XLU XLRE SPY QQQ IWM".split())
MIC_ALIAS = {"XNYS": "NYSE", "XNAS": "NASDAQ", "ARCX": "NYSE Arca"}


def require(test, message):
    if not test:
        raise ArtifactError(message)


def read_layout(payload, header):
    require(not payload.startswith(b"\xef\xbb\xbf"), "Unexpected CSV BOM")
    with io.StringIO(payload.decode("utf-8"), newline="") as source:
        rows = list(csv.reader(source, strict=True))
    require(bool(rows) and tuple(rows[0]) == header, "Unexpected physical header order or spelling")
    require(all(len(row) == len(header) for row in rows), "Invalid CSV row width")
    with io.StringIO(newline="") as canonical:
        csv.writer(canonical, lineterminator="\r\n").writerows(rows)
        require(canonical.getvalue().encode("utf-8") == payload, "Noncanonical CSV bytes")
    return rows[1:]


@cache
def exchange_schedule(mic):
    spec = CalendarSpec(mic, date(2020, 1, 2), FIRST_DATE, LAST_DATE, CALENDAR_VERSION)
    return SessionCalendar(spec)


def admit(root):
    """Verify the complete stored artifact and its explicit public path grammar."""
    outer = verify_artifact(root)
    payload = (root / MANIFEST).read_bytes()
    manifest = fields(
        strict_json(payload),
        {
            "contract",
            "sources",
            "selection",
            "information_source",
            "schema_version",
            "fictional",
            "dataset_id",
            "catalogue",
            "roles",
            "snapshot_metadata",
            "information_records",
            "files",
            "manifest_sha256",
        },
    )
    sealed = {key: item for key, item in manifest.items() if key != "manifest_sha256"}
    require(seal_manifest(sealed) == payload, "Invalid public manifest seal")
    require(
        manifest["contract"] == CONTRACT
        and type(manifest["schema_version"]) is int
        and manifest["schema_version"] == 1
        and manifest["fictional"] is True,
        "Incompatible compatibility contract",
    )
    require(
        manifest["dataset_id"] == outer.invocation_id and manifest["catalogue"] == HASHES,
        "Public identity or catalogue binding disagrees",
    )
    require(
        len(manifest["roles"]) == 14 and set(manifest["roles"]) == EXPECTED_ROLES,
        "Incorrect proxy role universe",
    )
    if manifest["information_source"] is not None:
        hex_digest(manifest["information_source"])
    seen = defaultdict(list)
    paths = {"coverage.json"}
    for row in manifest["snapshot_metadata"]:
        fields(
            row,
            {
                "prefix",
                "date",
                "index",
                "mic",
                "close",
                "stock_available",
                "fund_available",
                "evaluation",
                "treatment",
            },
        )
        treatment = row["treatment"]
        require(treatment.isascii() and treatment.isalpha(), "Invalid treatment label")
        day = date.fromisoformat(row["date"])
        require(
            row["prefix"] == f"snapshots/{treatment}/{day.isoformat()}",
            "Snapshot path does not match its identity",
        )
        require(
            row["mic"] in MIC_ALIAS and type(row["index"]) is int,
            "Invalid qualified session identity",
        )
        if seen[treatment]:
            prior_index, prior_day = seen[treatment][-1]
            require(
                row["index"] > prior_index and day > prior_day, "Snapshots are not chronological"
            )
        seen[treatment].append((row["index"], day))
        close = time_from_record(row["close"])
        require(
            close == exchange_schedule(row["mic"]).on(day).close_utc,
            "Closing instant differs from the listed session",
        )
        for key, offset in (("stock_available", 20), ("fund_available", 25), ("evaluation", 30)):
            require(
                time_from_record(row[key]) == close + timedelta(minutes=offset),
                "Snapshot clock is inconsistent with its closing session",
            )
        paths.update(
            f"{row['prefix']}/{layout}.{ext}" for layout in LAYOUTS for ext in ("csv", "jsonl")
        )
    require(bool(seen) and set(seen) == set(manifest["sources"]), "Incomplete source treatments")
    require(
        {key: [idx for idx, _ in rows] for key, rows in seen.items()} == manifest["selection"],
        "Snapshot selections disagree",
    )
    for identity in manifest["sources"].values():
        hex_digest(identity)
    for kind, count in manifest["information_records"].items():
        require(
            kind in INFORMATION_KINDS and type(count) is int and count > 0,
            "Unexpected or empty public information table",
        )
        paths.add(f"information/{kind}.jsonl")
    entries = {entry.path: entry.as_dict() for entry in outer.files if entry.path != MANIFEST}
    _check_paths([item["path"] for item in manifest["files"]])
    require(
        paths == entries.keys() and list(entries.values()) == manifest["files"],
        "Public files or file records differ from the sealed inventory",
    )
    return manifest


def read_information(root, manifest):
    last = max(row["evaluation"] for row in manifest["snapshot_metadata"])
    sources, issuers = {}, defaultdict(lambda: defaultdict(list))
    for kind, expected_count in manifest["information_records"].items():
        count = 0
        for row in json_rows(root / f"information/{kind}.jsonl"):
            validate_public_record(kind, row)
            rid, issuer = row["record_id"], row["issuer_id"]
            require(
                row["public_at"] <= last and rid not in sources,
                "Future or duplicate information source",
            )
            sources[rid] = row
            if kind != "forecast":
                issuers[issuer][kind].append(row)
            count += 1
        require(count == expected_count, "Information row count differs from its receipt")
    return sources, issuers


def reconcile_cell(raw, item, column, parent, snapshot):
    value, status, reason, unit, basis, clock, refs, target = item
    require(
        status in {"AVAILABLE", "MISSING", "NOT_APPLICABLE", "WITHHELD", "INVALID"}
        and ((value is not None) == (status == "AVAILABLE") == bool(raw))
        and type(refs) is list
        and (value is not None or bool(reason)),
        "CSV presence differs from qualified native status",
    )
    if clock is not None:
        time_from_record(clock)
        require(clock <= snapshot["evaluation"], "Observation comes from the future")
    for text in (status, reason, unit, basis, *refs):
        safe_text(text)
    if column["proposed_stage"] == "WITHHELD":
        require(not raw, "Unsupported column populated")
    if column["adapter_role"] == "currency_companion":
        require(raw == ("USD" if parent else ""), "Currency companion does not match its parent")
    if not raw:
        return
    if column["adapter_kind"] == "text":
        require(type(value) is str and value == raw, "Native text and CSV disagree")
        safe_text(raw)
        return
    require(type(value) in (int, float) and math.isfinite(value), "Nonfinite native value")
    require((column["adapter_kind"] == "rate") == (unit in RATE), "Incompatible native rate unit")
    try:
        numerical = Decimal(raw)
        factor = 1000 if unit in SCALE_1000 else 100 if unit in RATE else 1
        expected = Decimal(str(value)) * factor
        require(
            numerical.is_finite()
            and raw == format(value * factor, ".15g")
            and abs(numerical - expected) <= ROUNDTRIP * abs(expected),
            "Numeric value does not match canonical native roundtrip",
        )
    except InvalidOperation as exc:
        raise ArtifactError("Invalid CSV finite decimal") from exc


def close_enough(actual, expected, label):
    require(
        math.isclose(actual, expected, rel_tol=1e-12, abs_tol=0), f"Inconsistent native {label}"
    )


def verify_historical_values(observations, reports):
    """Reconcile published historical values and their exact supporting periods."""
    periods = sorted(reports, key=lambda row: row["target"])
    require(
        len({row["target"] for row in periods}) == len(periods),
        "Duplicate eligible fiscal periods",
    )

    def consecutive(rows, length):
        return len(rows) == length and all(
            a["period_end_exclusive"] == b["target"] for a, b in zip(rows, rows[1:])
        )

    def check(block, expected, *, prior=()):
        refs = {row["record_id"] for row in (*block, *prior)}
        clock = max((row["public_at"] for row in (*block, *prior)), default=None)
        end = block[-1]["period_end_exclusive"] if block else None
        for binding, (value, unit) in expected.items():
            actual, _, _, actual_unit, basis, available_at, cited, target = observations[binding]
            if value is None or unit == "date":
                require(actual == value, f"Inconsistent native {binding}")
            else:
                require(actual is not None, f"Missing native {binding}")
                close_enough(actual, value, binding)
            if actual is not None or cited:
                require(
                    len(cited) == len(refs)
                    and set(cited) == refs
                    and bool(refs)
                    and actual_unit == unit
                    and basis == BASIS
                    and available_at == clock
                    and target == end,
                    f"Incompatible historical lineage for {binding}",
                )

    def ratio(num, den):
        return num / den if den > 0 else None

    def inclusive_end(block):
        return (
            date.fromisoformat(block[-1]["period_end_exclusive"]) - timedelta(days=1)
        ).isoformat()

    def combine(rows):
        income = {
            key: sum(item["income"][key] for item in rows)
            for key in ("revenue", "ebit", "ebitda", "gross_profit", "net_income", "interest")
        }
        cash = {key: sum(row["cash_flow"][key] for row in rows) for key in ("cfo", "capex", "fcf")}
        return income | cash | {"dividends": sum(row["dividends"] for row in rows)}

    quarter = periods[-1:]
    balance = quarter[0]["balance"] if quarter else {}
    debt = balance["debt"] - balance["cash"] if balance else None
    check(
        quarter,
        {
            "net_debt": (debt, "USD_thousands"),
            "assets": (balance.get("assets"), "USD_thousands"),
            "cash": (balance.get("cash"), "USD_thousands"),
            "total_equity": (balance.get("equity"), "USD_thousands"),
            "current": (inclusive_end(quarter) if quarter else None, "date"),
        },
    )

    recent = periods[-4:] if consecutive(periods[-4:], 4) else []
    total = combine(recent) if recent else {}
    expected = {
        binding: (total.get(name), "USD_thousands")
        for binding, name in (
            ("revenue_ttm", "revenue"),
            ("ebitda_ttm", "ebitda"),
            ("ni_ttm", "net_income"),
            ("gross", "gross_profit"),
            ("cfo", "cfo"),
            ("capex", "capex"),
            ("fcf_ttm", "fcf"),
        )
    }
    expected["cash_dividends_ttm"] = (-total["dividends"] if total else None, "USD_thousands")
    for binding, num, den, unit in (
        ("operating_margin_ttm", total.get("ebit"), "revenue", "fraction"),
        ("fcf_margin_ttm", total.get("fcf"), "revenue", "fraction"),
        ("interest_coverage", total.get("ebitda"), "interest", "multiple"),
        ("dividend_payout", total.get("dividends"), "net_income", "fraction"),
        ("provider_net_debt_ebitda", debt, "ebitda", "multiple"),
    ):
        expected[binding] = (ratio(num, total[den]) if total else None, unit)
    check(recent, expected)

    prior = periods[-8:-4] if consecutive(periods[-8:], 8) else []
    earlier = combine(prior) if prior else {}
    growth = {}
    for binding, metric in (
        ("sales_growth_ttm_yoy", "revenue"),
        ("ebitda_growth_ttm", "ebitda"),
        ("fcf_growth_ttm", "fcf"),
    ):
        value = (
            ratio(total[metric] - earlier[metric], earlier[metric])
            if (earlier and total[metric] >= 0)
            else None
        )
        growth[binding] = (value, "fraction")
    check(recent, growth, prior=prior)

    annual = defaultdict(list)
    for item in periods:
        annual[item["target"][:4]].append(item)
    block = next((rows for rows in reversed(annual.values()) if consecutive(rows, 4)), [])
    total = combine(block) if block else {}
    check(
        block,
        {
            "sales_0": (total.get("revenue"), "USD_thousands"),
            "ni_0": (total.get("net_income"), "USD_thousands"),
            "margin_0": (
                ratio(total["net_income"], total["revenue"]) if total else None,
                "fraction",
            ),
            "annual": (inclusive_end(block) if block else None, "date"),
        },
    )


def verify_finance(snapshot, context, observations, sources, public, bar, *, issuer):
    cutoff = snapshot["evaluation"]
    public = {
        key: [row for row in rows if row["public_at"] <= cutoff] for key, rows in public.items()
    }
    reports = [row for row in public.get("report", ()) if row["report_type"] == "quarterly"]
    report = max(reports, default=None, key=lambda row: row["target"])
    terminal = bool(public.get("distress"))
    require(
        bool(context["distress_ref"]) == terminal, "Distress eligibility differs from public notice"
    )
    quote = context["quote"]
    require(
        bool(quote) == bool(bar and bar["status"] == "AVAILABLE"), "Qualified closing quote missing"
    )
    if quote:
        fields(
            quote,
            {
                "source_ref",
                "valuation_session",
                "closed_at",
                "available_at",
                "predates_latest_release",
            },
        )
        require(
            quote["closed_at"] == snapshot["close"]
            and quote["available_at"] == snapshot["stock_available"]
            and quote["valuation_session"] == snapshot["date"]
            and quote["source_ref"] == "quote:" + digest(observations["close"][6][0].encode()),
            "Closing quote does not match its treated source",
        )
        latest = sources.get(context["latest_release_ref"])
        if latest is not None:
            require(
                latest["public_at"] <= cutoff
                and quote["predates_latest_release"] == (snapshot["close"] < latest["actual_at"]),
                "Release and quotation clocks are inconsistent",
            )
    upcoming = context["upcoming"]
    if upcoming is not None:
        fields(upcoming, {"planned_at", "target", "schedule_ref", "public_at"})
        target = sources.get(upcoming["schedule_ref"], {})
        require(
            target.get("kind") == "schedule"
            and target["target"] == upcoming["target"]
            and target["public_at"] == upcoming["public_at"] <= cutoff
            and target["planned_at"] == upcoming["planned_at"] > cutoff,
            "Upcoming event does not have a causally published schedule",
        )
    for key in FINANCE_FIELDS:
        item = observations[key]
        for ref in item[6]:
            source = sources.get(ref)
            if source is None:
                require(
                    quote and ref == quote["source_ref"],
                    "Financial or forecast observation refers to an unknown source",
                )
                continue
            require(
                source["issuer_id"] == issuer
                and (bar is None or source["world_id"] == bar["world_id"]),
                f"Foreign issuer or world in financial lineage for {key}",
            )
            require(
                item[5] is not None and source["public_at"] <= item[5] <= cutoff,
                "Unavailable report or forecast leaked into a historical snapshot",
            )
            if source["kind"] == "report":
                require(source["report_type"] == "quarterly", "Incompatible published report type")
        if terminal:
            require(
                item[0] is None and item[2] == "TERMINAL_DISTRESS",
                "Known terminal distress admits an ordinary financial value",
            )
    if terminal:
        return
    verify_historical_values(observations, reports)
    values = {key: item[0] for key, item in observations.items()}
    if upcoming:
        d = time_from_record(upcoming["planned_at"]).astimezone(ZoneInfo("America/New_York")).date()
        require(values["earnings_date"] == d.isoformat(), "Earnings date is not its known schedule")
    if values["sales_fq"] is not None or values["ni_fq"] is not None:
        revenue, income = (observations[key] for key in ("sales_fq", "ni_fq"))
        require(
            report
            and upcoming
            and revenue[7] == income[7] == report["period_end_exclusive"] == upcoming["target"]
            and revenue[6] == income[6]
            and bool(revenue[6]),
            "Quarter estimates are not a joint next-quarter pair",
        )
        forecasts = [sources[ref] for ref in revenue[6]]
        require(
            all(row["target"] == revenue[7] and row["basis"] == revenue[4] for row in forecasts),
            "Quarter estimate uses an incompatible target or basis",
        )
        close_enough(revenue[0], median(row["revenue"] for row in forecasts), "quarter revenue")
        close_enough(income[0], median(row["net_income"] for row in forecasts), "quarter income")
    if values["sales_f"] is not None:
        annual, net = (observations[key] for key in ("sales_f", "ni_f"))
        require(
            len(annual[7]) == 4 and annual[6:8] == net[6:8] and annual[7][0][5:] == "01-01",
            "Annual estimate uses different periods or vintages",
        )
    shares = values["shares_outstanding"]
    if shares is not None:
        known = sources[observations["shares_outstanding"][6][0]]
        require(
            known["kind"] == "shares"
            and known["amount"] == shares
            and known["effective_at"] <= snapshot["close"],
            "Invalid outstanding shares",
        )
    cap = values["equity_value"]
    if cap is not None:
        require(
            shares is not None and quote and quote["source_ref"] in observations["equity_value"][6],
            "Market capitalization does not use treated close and outstanding shares",
        )
        close_enough(cap, bar["close"] * shares, "market capitalization")
        if values["enterprise_value"] is not None:
            close_enough(values["enterprise_value"], cap + values["net_debt"], "enterprise value")
        if values["earnings_yield_ttm"] is not None:
            close_enough(values["earnings_yield_ttm"], values["ni_ttm"] / cap, "earnings yield")
        if values["dividend_yield"] is not None:
            close_enough(
                values["dividend_yield"], -values["cash_dividends_ttm"] / cap, "dividend yield"
            )
    if values["fcf_ttm"] is not None:
        require(
            values["capex"] >= 0 and values["cash_dividends_ttm"] <= 0,
            "Cash-flow polarity violated",
        )
        close_enough(values["fcf_ttm"], values["cfo"] - values["capex"], "free cash flow")
    if values["forward_ev_ebitda"] is not None:
        require(
            values["enterprise_value"] > 0 and values["ebitda_ntm"] > 0,
            "Invalid positive forward-multiple denominator domain",
        )
        close_enough(
            values["forward_ev_ebitda"],
            values["enterprise_value"] / values["ebitda_ntm"],
            "forward EV/EBITDA",
        )


def verify_snapshot(root, catalogue, snapshot, sources, issuers):
    results = {}
    for layout in LAYOUTS:
        prefix = root / snapshot["prefix"]
        payload = (prefix / f"{layout}.csv").read_bytes()
        rows = read_layout(payload, catalogue.headers[layout])
        ids, symbols, counts = set(), set(), defaultdict(Counter)
        for csv_row, row in zip(rows, json_rows(prefix / f"{layout}.jsonl"), strict=True):
            fields(row, {"identity", "role", "context", "native_bar", "fields"})
            identity, bar, context = row["identity"], row["native_bar"], row["context"]
            require(
                identity not in ids and csv_row[0] not in symbols,
                "Duplicate canonical listing or benchmark role",
            )
            symbols.add(csv_row[0])
            ids.add(identity)
            require(csv_row[2] == MIC_ALIAS[snapshot["mic"]], "Incompatible venue alias")
            if layout == "stock":
                require(
                    csv_row[0].startswith("SYN")
                    and csv_row[1].startswith("Fictional ")
                    and identity == f"listing:{csv_row[0]}:{snapshot['mic']}"
                    and row["role"]
                    in {f"sector:{f}" for f in EXPECTED_ROLES - {"SPY", "QQQ", "IWM"}},
                    "Invalid fictional listing or sector identity",
                )
                if row["role"] == "sector:XLF":
                    require(
                        csv_row[3:5] == ["Finance", "Financial Conglomerates"], "Invalid XLF alias"
                    )
                if row["role"] == "sector:XLRE":
                    require(
                        csv_row[3:5] == ["Finance", "Real Estate Development"], "Invalid XLRE alias"
                    )
            else:
                require(
                    identity == f"fund:{csv_row[0]}"
                    and csv_row[1] == f"Synthetic {csv_row[0]} role"
                    and context is None,
                    "Invalid synthetic benchmark record",
                )
            if bar:
                validate_row(BARS if layout == "stock" else FUND_BARS, bar)
                require(
                    bar.get("listing_id", bar.get("fund_id")) == identity
                    and bar["session_date"] == snapshot["date"]
                    and bar["session_index"] == snapshot["index"]
                    and bar["available_at"]
                    == snapshot["close" if layout == "stock" else "fund_available"],
                    "Native closing bar has an incompatible identity or observation clock",
                )
            cells, native = {}, {}
            for column, raw, item in zip(
                catalogue.mappings[layout], csv_row, row["fields"], strict=True
            ):
                binding = column["canonical_binding"]
                parent = cells.get(binding.removeprefix("currency."))
                reconcile_cell(raw, item, column, parent, snapshot)
                counts[binding][item[1] if raw else f"{item[1]}:{item[2]}"] += 1
                if (
                    item[0] is not None
                    and item[4] in NATIVE_TECH
                    and binding not in FINANCE_FIELDS
                    and column["adapter_role"] != "currency_companion"
                ):
                    require(
                        item[5]
                        == snapshot["stock_available" if layout == "stock" else "fund_available"]
                        and item[7] == snapshot["date"],
                        f"Wrong technical session for {binding}: {item[5]}, {item[7]}",
                    )
                cells[binding], native[binding] = raw, item
            if bar and native["close"][0] is not None:
                require(
                    native["close"][0] == bar["close"], "CSV price uses a different market path"
                )
            if layout == "stock":
                fields(context, {"quote", "upcoming", "distress_ref", "latest_release_ref"})
                issuer = f"issuer:{csv_row[0]}"
                verify_finance(
                    snapshot, context, native, sources, issuers.get(issuer, {}), bar, issuer=issuer
                )
        require(
            bool(ids) and (layout == "stock" or symbols == EXPECTED_ROLES),
            "Incomplete snapshot universe",
        )
        results[layout] = (len(rows), counts, len(payload))
    return results


def verify_dataset(directory, catalogue):
    """Admit integrity, independently reconstruct the CSVs and check their cutoff lineage."""
    root = Path(directory)
    try:
        manifest = admit(root)
        sources, issuers = read_information(root, manifest)
        coverage = strict_json((root / "coverage.json").read_bytes())
        totals = {layout: defaultdict(Counter) for layout in LAYOUTS}
        shapes = {}
        for row in manifest["snapshot_metadata"]:
            result = verify_snapshot(root, catalogue, row, sources, issuers)
            shapes[row["prefix"]] = {}
            for layout, (count, counts, size) in result.items():
                shapes[row["prefix"]][layout] = {"rows": count, "csv_bytes": size}
                for binding, status in counts.items():
                    totals[layout][binding].update(status)
        require(set(coverage) == set(LAYOUTS), "Invalid coverage layouts")
        for layout in LAYOUTS:
            require(
                set(coverage[layout]) == totals[layout].keys(),
                "Coverage does not identify every binding",
            )
            for binding, counts in totals[layout].items():
                entry = coverage[layout][binding]
                require(
                    entry["counts"] == counts and entry["populated_rows"] == counts["AVAILABLE"],
                    "Coverage receipt differs from actual observations",
                )
        return manifest, shapes
    except (OSError, UnicodeError, ValueError, KeyError, TypeError, IndexError, csv.Error) as exc:
        if isinstance(exc, ArtifactError):
            raise
        raise ArtifactError(f"Invalid compatibility dataset: {exc}") from exc
