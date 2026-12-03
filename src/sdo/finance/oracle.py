"""Independent journal-to-report audit of the native 04A accounting records."""

import math
import re
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from fractions import Fraction

from .._contracts import canonical_json, digest, fields, iso_date
from .ledger import CLOSE, FINANCING, JOURNAL, OPENING, SHARES, STATEMENT, TABLES
from .model import LedgerError

# This checker deliberately does not call the production posting, rounding or report functions.
_DEBITS = ("cash", "receivables", "inventory", "net_ppe", "treasury")
_CREDITS = ("payables", "debt", "contributed")
_PERMANENT = {*_DEBITS, *_CREDITS, "retained"}
_EXPENSES = ("cogs", "opex", "depreciation", "interest", "tax")
_TEMP = {"revenue", *_EXPENSES}
_MATRIX = {
    "sale": ("receivables", "revenue", "NONCASH"),
    "collection": ("cash", "receivables", "OPERATING"),
    "purchase": ("inventory", "payables", "NONCASH"),
    "cost_of_sales": ("cogs", "inventory", "NONCASH"),
    "supplier_payment": ("payables", "cash", "OPERATING"),
    "operating_payment": ("opex", "cash", "OPERATING"),
    "depreciation": ("depreciation", "net_ppe", "NONCASH"),
    "capex": ("net_ppe", "cash", "INVESTING"),
    "interest_payment": ("interest", "cash", "OPERATING"),
    "tax_payment": ("tax", "cash", "OPERATING"),
    "draw": ("cash", "debt", "FINANCING"),
    "repayment": ("debt", "cash", "FINANCING"),
    "issue": ("cash", "contributed", "FINANCING"),
    "repurchase": ("treasury", "cash", "FINANCING"),
    "dividend": ("retained", "cash", "FINANCING"),
}


def _need(valid, explanation):
    if not valid:
        raise LedgerError("Accounting audit: " + explanation)


def _same(actual, expected, description):
    _need(type(actual) is type(expected), description + " type")
    if type(expected) is dict:
        _need(actual.keys() == expected.keys(), description + " fields")
        for key, value in expected.items():
            _same(actual[key], value, description + "." + key)
    elif type(expected) is list:
        _need(len(actual) == len(expected), description + " length")
        for got, wanted in zip(actual, expected, strict=True):
            _same(got, wanted, description)
    elif type(expected) is float:
        _need(
            math.isfinite(actual) and math.isclose(actual, expected, rel_tol=1e-10, abs_tol=1e-10),
            description,
        )
    else:
        _need(actual == expected, description)


def _num(value, minimum=0, maximum=10**15):
    _need(type(value) is int and minimum <= value <= maximum, "integer domain")
    return value


def _time(value):
    _need(type(value) is str and value.endswith("Z"), "UTC time required")
    dt = datetime.fromisoformat(value)
    _need(dt.tzinfo is UTC and value == dt.isoformat().replace("+00:00", "Z"), "noncanonical UTC")
    return dt


def _id(value, prefix=""):
    _need(
        type(value) is str
        and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.:-]{0,127}", value)
        and value.startswith(prefix),
        "record identifier",
    )
    return value


def _balance_signs(balances):
    for name, value in balances.items():
        _num(value, -(10**15))
        _need(name not in (*_DEBITS, *_EXPENSES) or value >= 0, "negative debit account")
        _need(name not in (*_CREDITS, "revenue") or value <= 0, "positive credit account")


def _facility(record, known, *, opening_sales=None):
    if record is None:
        return 0
    fields(record, {"annual_revenue", "known_at", "basis", "source_ref", "limit"})
    revenue = _num(record["annual_revenue"], -(10**15))
    _need(_time(record["known_at"]) <= known, "future facility basis")
    _id(record["source_ref"])
    if record["basis"] == "opening_annualized_prior_sales":
        if opening_sales is not None:
            _need(revenue == 4 * opening_sales, "opening facility assumption mismatch")
    else:
        _need(record["basis"] == "disclosed_annual_revenue", "unknown facility basis")
    result = 2 * max(revenue, 0)
    _same(record["limit"], result, "facility limit")
    return result


def _posting(row, identity, begin, end):
    fields(
        row,
        identity.keys()
        | {
            "transaction_id",
            "occurred_at",
            "kind",
            "debit",
            "credit",
            "tag",
            "amount_int",
            "action_ref",
        },
    )
    tx = _id(row["transaction_id"])
    at = _time(row["occurred_at"])
    _need(begin <= at < end, "transaction outside its fiscal quarter")
    kind = row["kind"]
    if kind == "close:revenue":
        matrix = ("revenue", "retained", "CLOSING")
    elif isinstance(kind, str) and kind.startswith("close:") and kind[6:] in _EXPENSES:
        matrix = ("retained", kind[6:], "CLOSING")
    else:
        _need(kind in _MATRIX, "unknown journal classification")
        matrix = _MATRIX[kind]
    _need((row["debit"], row["credit"], row["tag"]) == matrix, "journal posting matrix or tag")
    _num(row["amount_int"])
    if kind in ("issue", "repurchase"):
        _id(row["action_ref"])
    else:
        _need(row["action_ref"] is None, "unexpected share link")
    return tx, at


def _shares(action, posting, identity):
    fields(
        action,
        identity.keys()
        | {
            "action_id",
            "transaction_id",
            "effective_at",
            "kind",
            "quantity",
            "share_scale",
            "price_usd",
            "price_ref",
            "price_known_at",
            "price_basis",
            "amount_int",
        },
    )
    _same(action["share_scale"], 1000, "share scale")
    _need(
        action["action_id"] == posting["action_ref"]
        and action["kind"] == posting["kind"]
        and action["effective_at"] == posting["occurred_at"]
        and _time(action["price_known_at"]) <= _time(action["effective_at"])
        and action["price_basis"] == "unadjusted-usd-per-share-v1",
        "invalid share-action price lineage",
    )
    _id(action["price_ref"])
    quantity = _num(action["quantity"], 1, 10**12)
    _need(type(action["price_usd"]) is str, "exact price text expected")
    price = Decimal(action["price_usd"])
    _need(
        price.is_finite() and 0 < price <= 10**15 and price.as_tuple().exponent >= -12,
        "price domain",
    )
    with localcontext() as context:
        context.prec = 60
        expected = int((price * quantity).to_integral_value(rounding=ROUND_HALF_EVEN))
    _need(expected > 0, "share consideration must post a positive amount")
    _same(action["amount_int"], expected, "share consideration")
    _same(posting["amount_int"], expected, "share journal amount")
    return quantity if posting["kind"] == "issue" else -quantity


def _settlements(receipts, journal, balances, facility, identity, begin, end):
    last_stamp, last_offset = begin, 0
    funded, batches = set(), set()
    distressed = False
    for row in receipts:
        _need(not distressed, "continued after unfunded obligations")
        when = _time(row["occurred_at"])
        index = _num(row["journal_offset"], 0, len(journal))
        _need(last_stamp <= when < end and index >= last_offset, "out-of-order facility evidence")
        _need(
            index == 0 or _time(journal[index - 1]["occurred_at"]) <= when,
            "facility receipt timed before its journal prefix",
        )
        last_stamp, last_offset = when, index
        cash, debt = balances[index]["cash"], -balances[index]["debt"]
        if row["type"] == "FACILITY_UPDATE":
            preceding = facility
            facility = row["facility"]
            limit = _facility(facility, when)
            if preceding is not None and preceding["basis"] == "disclosed_annual_revenue":
                _need(_time(preceding["known_at"]) < when, "duplicate facility disclosure instant")
            _need(
                facility["basis"] == "disclosed_annual_revenue"
                and _time(facility["known_at"]) == when,
                "invalid facility update provenance",
            )
            expected = {
                "type": "FACILITY_UPDATE",
                "facility": facility,
                "debt": debt,
                "capacity": max(0, limit - debt),
                "status": "OVER_LIMIT" if debt > limit else "WITHIN_LIMIT",
            }
        else:
            _need(row["type"] == "PAYMENT", "unknown financing receipt")
            limit = _facility(facility, when)
            capacity = max(0, limit - debt)
            batch = _id(row["batch_id"])
            _need(batch not in batches, "duplicate facility batch")
            batches.add(batch)
            floor = _num(row["floor"])
            obligations = row["obligations"]
            identifiers = []
            planned = balances[index].copy()
            for op in obligations:
                tx, at = _posting(op, identity, begin, end)
                for key, value in identity.items():
                    _same(op[key], value, "obligation identity")
                _need(
                    at == when and op["credit"] == "cash" and op["tag"] != "CLOSING",
                    "improper scheduled payment",
                )
                # Check the full proposed batch before discretionary declines or funding.
                # Each obligation credits cash, which may go negative during planning.
                account, amount = op["debit"], op["amount_int"]
                planned[account] += amount
                balance = planned[account]
                _need(
                    abs(balance) <= 10**15 and (account not in _CREDITS or balance <= 0),
                    f"scheduled payment noncash account balance for {account}",
                )
                planned["cash"] -= amount
                _num(planned["cash"], -(10**15))
                identifiers.append(tx)
            _need(len(set(identifiers)) == len(identifiers), "duplicate scheduled obligations")
            required = floor + sum(op["amount_int"] for op in obligations)
            declined = []
            priorities = {"repurchase": 0, "dividend": 1, "capex": 2}
            for op in sorted(obligations, key=lambda item: priorities.get(item["kind"], 3)):
                if required <= cash + capacity or op["kind"] not in priorities:
                    break
                required -= op["amount_int"]
                declined.append(op["transaction_id"])
            accepted = [
                op["transaction_id"] for op in obligations if op["transaction_id"] not in declined
            ]
            shortfall = max(0, required - cash - capacity)
            distressed = shortfall > 0
            draw = max(0, required - cash) if not distressed else 0
            draw_id = "sys:draw:" + batch
            posted = ([] if distressed else accepted) if not draw else [draw_id, *accepted]
            actual = journal[index : index + len(posted)]
            _need(
                [item["transaction_id"] for item in actual] == posted,
                "unposted financing or payment",
            )
            if draw:
                _need(
                    actual[0]["kind"] == "draw"
                    and actual[0]["amount_int"] == draw
                    and _time(actual[0]["occurred_at"]) == when
                    and debt + draw <= limit,
                    "facility draw amount or limit violation",
                )
                funded.add(draw_id)
            expected_obligations = [op for op in obligations if op["transaction_id"] in accepted]
            if not distressed:
                _same(actual[int(bool(draw)) :], expected_obligations, "settled obligation records")
            else:
                _need(index == len(journal), "journal continued after distress")
            _need(
                not (set(declined) & set(posted)),
                "declined obligation was posted",
            )
            ending = balances[index + len(posted)]
            ending_cash, ending_debt = ending["cash"], -ending["debt"]
            _need(distressed or ending_cash >= floor, "settled batch fails its cash floor")
            expected = {
                "type": "PAYMENT",
                "batch_id": batch,
                "facility": facility,
                "cash_before": cash,
                "debt_before": debt,
                "capacity": capacity,
                "floor": floor,
                "over_limit": facility is not None and debt > limit,
                "obligations": obligations,
                "declined": declined,
                "unfunded": accepted if distressed else [],
                "posted": posted,
                "draw": draw,
                "cash_after": ending_cash,
                "debt_after": ending_debt,
                "shortfall": shortfall,
                "status": "UNFUNDED" if distressed else "SETTLED",
            }
            last_offset = index + len(posted)
        expected |= identity | {"occurred_at": row["occurred_at"], "journal_offset": index}
        _same(row, expected, "financing receipt")
    _need(
        funded == {row["transaction_id"] for row in journal if row["kind"] == "draw"},
        "unapproved or unposted financing draw",
    )
    return facility, distressed


def _audit_period(group, identity, opening, begin, end, seen, action_ids):
    journal = group[JOURNAL]
    shares = {item["transaction_id"]: item for item in group[SHARES]}
    _need(len(shares) == len(group[SHARES]), "duplicate share journal linkage")
    initial = opening["signed_balances"] | {label: 0 for label in _TEMP}
    debits, credits, flow = Counter(), Counter(), Counter()
    amounts = Counter()
    current = initial.copy()
    balances = [current.copy()]
    open_shares = _num(opening["outstanding_shares"], 1, 10**12)
    outstanding = open_shares
    days = (end.date() - begin.date()).days
    share_days, last_share_day = 0, begin.date()
    closes = []
    last = begin
    for row in journal:
        tx, at = _posting(row, identity, begin, end)
        _need(tx not in seen and at >= last, "duplicate or out-of-order journal entry")
        seen.add(tx)
        last = at
        kind = row["kind"]
        if kind.startswith("close:"):
            closes.append(row)
        else:
            _need(not closes, "economic posting after closing entries")
            amount = row["amount_int"]
            amounts[kind] += amount
            if row["debit"] == "cash":
                flow[row["tag"]] += amount
            if row["credit"] == "cash":
                flow[row["tag"]] -= amount
        if kind in ("issue", "repurchase"):
            action = shares.pop(tx, None)
            _need(
                action is not None and action["action_id"] not in action_ids,
                "missing or duplicate share action",
            )
            action_ids.add(action["action_id"])
            share_days += (at.date() - last_share_day).days * outstanding
            last_share_day = at.date()
            outstanding += _shares(action, row, identity)
            _num(outstanding, 1, 10**12)
        debits[row["debit"]] += row["amount_int"]
        credits[row["credit"]] += row["amount_int"]
        for account in (row["debit"], row["credit"]):
            current[account] = initial[account] + debits[account] - credits[account]
        _balance_signs(current)
        balances.append(current.copy())
    _need(not shares, "unmatched share action")
    share_days += (end.date() - last_share_day).days * outstanding
    facility, distressed = _settlements(
        group[FINANCING],
        journal,
        balances,
        opening["facility_at_open"],
        identity,
        begin,
        end,
    )
    statements = group[STATEMENT]
    if not statements:
        _need(not closes and not group[CLOSE], "closing activity without a complete statement")
        return None, facility, distressed
    _need(len(statements) == 1 and not distressed, "invalid completed period under distress")
    reported = statements[0]
    close_at = (end - timedelta(microseconds=1)).isoformat().replace("+00:00", "Z")
    revenue, cogs = amounts["sale"], amounts["cost_of_sales"]
    gross = revenue - cogs
    op = amounts["operating_payment"]
    dep, interest = amounts["depreciation"], amounts["interest_payment"]
    ebitda = gross - op
    ebit = ebitda - dep
    pretax = ebit - interest
    tax = amounts["tax_payment"]
    with localcontext() as calculation:
        calculation.prec = 40
        expected_tax = int(
            (Decimal(max(0, pretax)) * Decimal("0.21")).to_integral_value(rounding=ROUND_HALF_EVEN)
        )
    _same(tax, expected_tax, "tax policy")
    ni = pretax - tax
    expected_closes = {
        k: v
        for k, v in dict(
            zip(
                ("revenue", *_EXPENSES),
                (revenue, cogs, op, dep, interest, tax),
                strict=True,
            )
        ).items()
        if v
    }
    _need(len(closes) == len(expected_closes), "incorrect number of temporary account postings")
    for row in closes:
        account = row["kind"][6:]
        _need(
            row["occurred_at"] == close_at
            and row["transaction_id"] == f"sys:close:{identity['period']}:{account}",
            "closing chronology or ID",
        )
        _same(row["amount_int"], expected_closes.pop(account), "temporary amount")
    _need(
        all(value == 0 for name, value in current.items() if name in _TEMP),
        "temporary account persists",
    )
    _need(sum(current.values()) == 0, "trial balance")
    permanent = {key: current[key] for key in _PERMANENT}
    assets = current["cash"] + current["receivables"] + current["inventory"] + current["net_ppe"]
    liabilities = -(current["payables"] + current["debt"])
    equity = -(current["contributed"] + current["retained"] + current["treasury"])
    _need(assets == liabilities + equity, "balance sheet identity")
    cfo = flow["OPERATING"]
    wc = current["receivables"] + current["inventory"] + current["payables"]
    opening_wc = initial["receivables"] + initial["inventory"] + initial["payables"]
    cfi, cff = flow["INVESTING"], flow["FINANCING"]
    _need(cfo == ni + dep - (wc - opening_wc), "cash and accrual CFO differ")
    _need(
        cfi == -amounts["capex"]
        and cff
        == amounts["draw"]
        - amounts["repayment"]
        + amounts["issue"]
        - amounts["repurchase"]
        - amounts["dividend"],
        "CFI/CFF reconciliation",
    )
    _need(current["cash"] - initial["cash"] == cfo + cfi + cff, "cash roll")
    _need(
        -current["retained"] == -initial["retained"] + ni - amounts["dividend"],
        "retained earnings roll",
    )
    _need(
        current["contributed"] == initial["contributed"] - amounts["issue"]
        and current["treasury"] == initial["treasury"] + amounts["repurchase"],
        "equity movement",
    )
    seal = digest(b"".join(canonical_json(row) + b"\n" for row in journal))
    closing_sha = digest(
        canonical_json(
            identity
            | {
                "signed_balances": permanent,
                "outstanding_shares": outstanding,
                "transaction_sha256": seal,
            }
        )
    )
    closes_by_name = {row["account"]: row for row in group[CLOSE]}
    _need(
        len(group[CLOSE]) == len(current) and closes_by_name.keys() == current.keys(),
        "missing or duplicate closing account",
    )
    for name, value in current.items():
        expected = identity | {
            "account": name,
            "opening_int": initial[name],
            "closing_int": value,
            "signed_movement_int": value - initial[name],
            "transaction_sha256": seal,
            "closing_sha256": closing_sha,
        }
        _same(closes_by_name[name], expected, "account " + name)
    eps = Fraction(ni * days, share_days)
    expected = identity | {
        "closed_at": close_at,
        "transaction_sha256": seal,
        "closing_sha256": closing_sha,
        "status": "CLOSED",
        "liquidity": "SETTLED",
        "facility_condition": "NO_FACILITY"
        if facility is None
        else ("OVER_LIMIT" if -current["debt"] > facility["limit"] else "WITHIN_LIMIT"),
        "economic_equity": "NONPOSITIVE_EQUITY" if equity <= 0 else "POSITIVE_EQUITY",
        "income": {
            "revenue": revenue,
            "cogs": cogs,
            "gross_profit": gross,
            "cash_operating_expenses": op,
            "ebitda": ebitda,
            "depreciation": dep,
            "ebit": ebit,
            "interest": interest,
            "pretax_income": pretax,
            "income_tax": tax,
            "net_income": ni,
        },
        "balance": {
            **{key: current[key] for key in _DEBITS},
            **{key: -current[key] for key in (*_CREDITS, "retained")},
            "assets": assets,
            "liabilities": liabilities,
            "equity": equity,
        },
        "cash_flow": {
            "cfo": cfo,
            "cfi": cfi,
            "cff": cff,
            "capex": amounts["capex"],
            "fcf": cfo - amounts["capex"],
        },
        "shares": {
            "opening": open_shares,
            "outstanding": outstanding,
            "share_days": share_days,
            "period_days": days,
            "weighted_average": float(Fraction(share_days, days)),
        },
        "eps_ratio": [eps.numerator, eps.denominator],
        "eps": float(eps),
    }
    _same(reported, expected, "statement")
    return (permanent, outstanding), facility, False


def audit_company(records, *, expected_opening=None):
    """Audit one issuer, including a terminal open or distressed period."""
    try:
        groups = defaultdict(lambda: defaultdict(list))
        last_period = {}
        for table, record in records:
            _need(table in TABLES and type(record) is dict, "unexpected accounting table")
            period_id = record["period"]
            _need(
                type(period_id) is str and last_period.get(table, period_id) <= period_id,
                "out-of-order fiscal records",
            )
            last_period[table] = period_id
            groups[period_id][table].append(record)
        _need(bool(groups), "empty company evidence")
        seen, actions, totals = set(), set(), Counter()
        carry, last_end, previous_facility, company = None, None, None, None
        for period_id, group in sorted(groups.items()):
            _need(len(group[OPENING]) == 1, "one opening per period required")
            opening = group[OPENING][0]
            start_day, end_day = (
                iso_date(opening["period_start"]),
                iso_date(opening["period_end_exclusive"]),
            )
            n = start_day.year * 12 + start_day.month + 2
            _need(
                start_day.day == 1
                and end_day == date(n // 12, n % 12 + 1, 1)
                and period_id == opening["period_start"],
                "invalid fiscal quarter",
            )
            if last_end is not None:
                _need(
                    last_end == start_day and carry is not None, "invalid cross-period continuation"
                )
            group_company = (
                _id(opening["world_id"], "world:SYN"),
                _id(opening["issuer_id"], "issuer:SYN"),
            )
            if company is not None:
                _need(company == group_company, "issuer changed between periods")
            company = group_company
            identity = {
                "world_id": company[0],
                "issuer_id": company[1],
                "period": period_id,
                "period_start": start_day.isoformat(),
                "period_end_exclusive": end_day.isoformat(),
                "currency": "USD",
                "scale": 1000,
                "basis": "sdo-operating-accounting-usd-v1",
                "method": "sdo-ledger-v1",
            }
            fields(
                opening,
                identity.keys()
                | {
                    "signed_balances",
                    "outstanding_shares",
                    "share_scale",
                    "prior_quarterly_sales",
                    "facility_at_open",
                },
            )
            for table in group:
                for row in group[table]:
                    for key, value in identity.items():
                        _same(row[key], value, "context " + key)
            _same(opening["share_scale"], 1000, "opening share scale")
            balances = fields(opening["signed_balances"], _PERMANENT)
            _balance_signs(balances)
            _need(sum(balances.values()) == 0, "opening balance identity")
            begin, end = (datetime.combine(value, time.min, UTC) for value in (start_day, end_day))
            if last_end is None:
                prior_sales = _num(opening["prior_quarterly_sales"])
                _facility(opening["facility_at_open"], begin, opening_sales=prior_sales)
                if expected_opening is not None:
                    _same(balances, dict(expected_opening.accounts), "original opening")
                    _same(opening["outstanding_shares"], expected_opening.shares, "original shares")
                    _same(prior_sales, expected_opening.prior_quarterly_sales, "original sales")
            else:
                _same(opening["prior_quarterly_sales"], None, "opening prior sales scope")
                _same(balances, carry[0], "opening account carry-forward")
                _same(opening["outstanding_shares"], carry[1], "opening share carry-forward")
                _same(opening["facility_at_open"], previous_facility, "facility carry-forward")
            carry, previous_facility, distressed = _audit_period(
                group,
                identity,
                opening,
                begin,
                end,
                seen,
                actions,
            )
            totals["periods"] += 1
            totals["transactions"] += len(group[JOURNAL])
            totals["share_actions"] += len(group[SHARES])
            totals["completed"] += bool(carry)
            totals["distressed"] += distressed
            totals["open"] += carry is None and not distressed
            last_end = end_day
        return dict(totals)
    except (ArithmeticError, AttributeError, KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, LedgerError):
            raise
        raise LedgerError(f"Inadmissible native accounting evidence: {exc}") from exc
