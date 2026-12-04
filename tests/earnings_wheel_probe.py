"""Exercise 04C admission and earnings prices using the installed offline wheel."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from earnings_case import config, histories

from sdo.earnings.model import Mechanism, ResponsePolicy
from sdo.earnings.plan import ResponsePlan
from sdo.market.engine import MarketEngine


def main():
    with TemporaryDirectory() as directory:
        market = config(n=1)
        _, history, _ = histories(Path(directory), market)
        plan = ResponsePlan(market, history, ResponsePolicy(8187, Mechanism.PEAD))
        engine = MarketEngine(market, response=plan)
        attribution = sum(len(day) for block in engine.blocks(32) for day in block.earnings)
        qualified = sum(event.status == "QUALIFIED" for event in plan.events)
    assert attribution > 0 and qualified > 0
    print(
        "EARNINGS_WHEEL_SMOKE "
        + json.dumps(
            {
                "qualified_events": qualified,
                "applied_contributions": attribution,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
