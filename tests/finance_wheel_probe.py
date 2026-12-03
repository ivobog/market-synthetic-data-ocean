"""Independent ledger smoke from the installed wheel."""

import json

from finance_cases import ISSUER, ledger, reference_period

from sdo.finance.oracle import audit_company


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


if __name__ == "__main__":
    main()
