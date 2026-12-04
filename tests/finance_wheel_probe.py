"""Independent ledger smoke from the installed wheel."""

import json
from collections import defaultdict
from datetime import UTC, date, datetime

from finance_cases import ISSUER, ledger, reference_period

from sdo.finance.economics import CompanyHistory, Economy
from sdo.finance.history import CompanyInput, history_records
from sdo.finance.ledger import JOURNAL
from sdo.finance.observations import DisclosedQuarter, compile_financial
from sdo.finance.oracle import audit_company
from sdo.finance.qualification import audit_history, audit_observations


def main():
    subject = ledger(ISSUER)
    statement = reference_period(subject, actions=True)
    receipt = audit_company(subject.records())
    assert statement["income"]["net_income"] == 3752
    assert statement["cash_flow"]["cfo"] == 2752
    assert statement["shares"]["share_days"] == 910029
    assert receipt["completed"] == 1
    assert receipt["transactions"] == 19
    print("FINANCE_WHEEL_SMOKE " + json.dumps(receipt, sort_keys=True))
    issuer = CompanyInput(ISSUER, "sector:XLK")
    model = Economy(1772, "world:SYNTECH", date(2024, 1, 1))
    company = CompanyHistory(model, issuer.issuer, issuer.sector)
    company.advance(4)
    evidence = audit_history(tuple(history_records(company)), issuer)
    assert evidence["closed"] == 4
    journal = defaultdict(list)
    for name, row in company.ledger.records():
        if name == JOURNAL:
            journal[row["period"]].append(row)
    reports = [
        DisclosedQuarter.bind(
            row.statement,
            journal[row.period.id],
            datetime.combine(row.period.end, datetime.min.time(), UTC),
            f"fixture:{row.period.id}",
        )
        for row in company.results
    ]
    cutoff = datetime(2025, 1, 1, tzinfo=UTC)
    observations = compile_financial(model.world, issuer.issuer, cutoff, reports)
    assert observations["revenue_ttm"]["value"] > 0
    assert observations["revenue_growth_ttm_yoy"]["value"] is None
    checked = audit_observations(observations, reports, cutoff)
    print("COMPANY_FINANCE_WHEEL_SMOKE " + json.dumps({"checked": checked, **evidence}))


if __name__ == "__main__":
    main()
