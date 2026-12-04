"""Independent paired-treatment and TVIE release comparisons for review evidence."""

import argparse
import json
import math
from collections import Counter
from pathlib import Path

from sdo._contracts import canonical_json
from sdo.compatibility.verification import admit
from sdo.public_data import json_rows
from sdo.technical import Catalogue

TREATED = set(
    "equity_value enterprise_value earnings_yield_ttm dividend_yield forward_ev_ebitda "
    "forward_ev_sales".split()
)
SHARED = set(
    "sales_0 ni_0 sales_f ni_f sales_fq ni_fq revenue_ttm ebitda_ttm ni_ttm net_debt "
    "cash assets cfo capex shares_outstanding analyst_eps_f annual current earnings_date".split()
)


def paired(root, catalogue):
    manifest = admit(root)
    snapshots = {(row["treatment"], row["date"]): row for row in manifest["snapshot_metadata"]}
    columns = [row["canonical_binding"] for row in catalogue.mappings["stock"]]
    days = sorted(day for treatment, day in snapshots if treatment == "efficient")

    def native(label, day):
        prefix = snapshots[label, day]["prefix"]
        for row in json_rows(root / prefix / "stock.jsonl"):
            yield row["identity"], dict(zip(columns, row["fields"], strict=True))

    proof = []
    for day in days:
        for treatment in ("pead", "reversal"):
            changed = Counter()
            example = None
            for (issuer, a), (other, b) in zip(
                native("efficient", day), native(treatment, day), strict=True
            ):
                if issuer != other or any(a[key] != b[key] for key in SHARED):
                    raise ValueError("Paired economics, clocks or financial vintage diverged")
                for key in TREATED | {"close", "sma50", "rsi", "adx", "atrp"}:
                    if a[key][0] != b[key][0]:
                        changed[key] += 1
                ev_a, ev_b = a["enterprise_value"][0], b["enterprise_value"][0]
                sales_a, sales_b = a["forward_ev_sales"][0], b["forward_ev_sales"][0]
                if sales_a is not None and sales_b is not None:
                    if not math.isclose(ev_a / sales_a, ev_b / sales_b, rel_tol=1e-13):
                        raise ValueError("A price path changed the admitted NTM sales denominator")
                if example is None and a["equity_value"][0] != b["equity_value"][0]:
                    example = {
                        "listing": issuer,
                        "efficient": {key: a[key][0] for key in TREATED | {"close", "rsi"}},
                        treatment: {key: b[key][0] for key in TREATED | {"close", "rsi"}},
                    }
            proof.append(
                {
                    "date": day,
                    "compared": ["efficient", treatment],
                    "changed": dict(changed),
                    "representative_listing": example,
                }
            )
    return proof


def compare(first, second):
    comparison = {}
    for name, a in first["fixtures"].items():
        b = second["fixtures"][name]
        if any(a[key] != b[key] for key in ("stock_sha256", "etf_sha256")):
            raise ValueError("Frozen TVIE fixture inputs differ")
        comparison[name] = {
            "stock_sha256": a["stock_sha256"],
            "etf_sha256": a["etf_sha256"],
            "equal_sections": [key for key in a if a[key] == b[key]],
            "changed_sections": [key for key in a if a[key] != b[key]],
            "v1.7.3_input_readiness": a["inputReadiness"],
            "v1.7.4_input_readiness": b["inputReadiness"],
        }
    rows = []
    for a, b in zip(first["snapshots"], second["snapshots"], strict=True):
        if (a["date"], a["treatment"]) != (b["date"], b["treatment"]):
            raise ValueError("Actual consumer snapshots differ")
        rows.append(
            {
                "date": a["date"],
                "treatment": a["treatment"],
                "scores_and_strategies_equal": a["scores_sha256"] == b["scores_sha256"],
                "same_release_restores_exact": a["restored_equal"] and b["restored_equal"],
                "nested_sections_changed": [
                    key for key in a["detail"] if a["detail"][key] != b["detail"][key]
                ],
                "note": "Only exact frozen service payload sections are compared here.",
            }
        )
    return {"fixtures": comparison, "generated": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paired", type=Path)
    parser.add_argument("v173", type=Path)
    parser.add_argument("v174", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    first, second = (json.loads(path.read_bytes()) for path in (args.v173, args.v174))
    independently = paired(args.paired, Catalogue.load("contracts"))
    args.output.write_bytes(
        canonical_json(compare(first, second) | {"treatments": independently}) + b"\n"
    )


if __name__ == "__main__":
    main()
