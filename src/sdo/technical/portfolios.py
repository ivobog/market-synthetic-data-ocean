"""Equal-weight fictional benchmarks formed from causal stock inputs."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import numpy as np

from ..identity import _ROLES, _SECTOR_ROLES, Entity
from .inputs import (
    AVAILABLE,
    FUND_BASIS,
    INVALID,
    MISSING,
    PRICE_BASIS,
    RETURN_BASIS,
    ObservationError,
    PriceFrame,
    source_id,
    stamp,
)

POLICY = "sdo-open-equal-weight-v1"
RANGE_KIND = "weighted_constituent_extrema_bounds"
UNITS = 1_000_000
FUND_DELAY = timedelta(minutes=25)
STOCK_DELAY = timedelta(minutes=20)
EVALUATION_DELAY = timedelta(minutes=30)


@dataclass(frozen=True, slots=True)
class ShareCount:
    shares: int
    known_at: datetime
    source_id: str

    def __post_init__(self):
        if (
            type(self.shares) is not int
            or not 0 < self.shares < 2**63
            or type(self.known_at) is not datetime
            or self.known_at.tzinfo is not UTC
            or type(self.source_id) is not str
            or not self.source_id
        ):
            raise ObservationError("Expected a positive immutable synthetic share-count input")


def validate_weights(weights):
    result = np.asarray(weights, dtype=float)
    if (
        result.ndim != 1
        or not len(result)
        or not np.all(np.isfinite(result) & (result >= 0))
        or abs(float(result.sum()) - 1) > 1e-12
    ):
        raise ObservationError("Weights must be finite, nonnegative and sum to one")
    return result


def portfolio_step(previous_nav, prior, current, weights):
    """Compute weighted relative prices with explicit return and NAV reconciliation."""
    weights = validate_weights(weights)
    prior, current = np.asarray(prior), np.asarray(current)
    if (
        not np.isfinite(previous_nav)
        or previous_nav <= 0
        or prior.ndim != 1
        or len(prior) != len(weights)
        or current.shape != (len(prior), 4)
        or not np.all(np.isfinite(prior) & (prior > 0))
        or not np.all(np.isfinite(current) & (current > 0))
        or not np.all(current[:, 2] <= np.minimum(current[:, 0], current[:, 3]))
        or not np.all(current[:, 1] >= np.maximum(current[:, 0], current[:, 3]))
    ):
        raise ObservationError("Invalid constituent prices or prior NAV")
    with np.errstate(over="ignore", invalid="ignore", divide="ignore", under="ignore"):
        relative = current / prior[:, None]
        gross = np.sum(relative * weights[:, None], axis=0)
        # Sum relative prices for all legs and independently reconcile the stated return formula.
        simple = float(np.sum((relative[:, 3] - 1) * weights))
        prices = previous_nav * gross
        nav_from_return = previous_nav * (1 + simple)
        aum = float(prices[3] * UNITS)
    if (
        not np.all(np.isfinite(prices) & (prices > 0))
        or not np.isfinite(aum)
        or aum <= 0
        or not np.isclose(prices[3], nav_from_return, rtol=1e-10, atol=0)
        or not prices[2] <= min(prices[0], prices[3]) <= max(prices[0], prices[3]) <= prices[1]
    ):
        raise ObservationError("Proxy price, return, NAV or AUM does not reconcile")
    return prices, simple, aum


class Portfolios:
    def __init__(self, world, listings, funds, shares, session, quotes):
        self.world = world
        self.listings = listings
        if any(
            type(row.exists_from) is not date
            or row.exists_from > session.date
            or (row.exists_to is not None and row.exists_to <= session.date)
            for row in listings
        ):
            raise ObservationError("Technical portfolio scope requires fixed listing lifecycles")
        supplied = {fund.entity_id: fund for fund in funds}
        for identity, fund in supplied.items():
            role = identity.removeprefix("fund:")
            expected_sector = f"sector:{role}" if role in _SECTOR_ROLES else None
            if (
                identity != f"fund:{role}"
                or role not in _ROLES
                or fund.sector_id != expected_sector
            ):
                raise ObservationError("Fund membership conflicts with the declared benchmark role")
        self.funds = tuple(
            supplied.get(f"fund:{role}")
            or Entity(
                f"fund:{role}",
                "fund",
                f"Synthetic {role} role",
                sector_id=f"sector:{role}" if role in _SECTOR_ROLES else None,
            )
            for role in sorted(_ROLES)
        )
        listing_ids = {row.entity_id for row in listings}
        if set(shares) - listing_ids or any(
            type(value) is not ShareCount for value in shares.values()
        ):
            raise ObservationError("Share counts must reference declared listings")
        self.shares = tuple(shares.get(row.entity_id) for row in listings)
        self.all = np.arange(len(listings))
        self.groups = {}
        for fund in self.funds:
            match = "sector:XLK" if fund.entity_id == "fund:QQQ" else fund.sector_id
            self.groups[fund.entity_id] = (
                self.all
                if match is None
                else np.array(
                    [i for i, listing in enumerate(listings) if listing.sector_id == match],
                    dtype=int,
                )
            )
        self.previous = quotes
        self.nav = np.full(len(self.funds), 100.0)
        self.last_clock = [session.close_utc + FUND_DELAY] * len(self.funds)
        self.initial_session = session

    def opening_records(self):
        day = self.initial_session.date.isoformat()
        for fund in self.funds:
            yield {
                "world_id": self.world,
                "fund_id": fund.entity_id,
                "mic": self.initial_session.mic,
                "session_index": self.initial_session.index,
                "session_date": day,
                "nav": 100.0,
                "units": UNITS,
                "aum": 100.0 * UNITS,
                "basis_id": FUND_BASIS,
                "currency": "USD",
                "available_at": stamp(self.initial_session.close_utc + FUND_DELAY),
                "status": AVAILABLE,
                "policy_id": POLICY,
            }

    def step(self, session, previous_session, frame, *, effective_to=None, records=True):
        """Keep NAV unqualified after a broken chain and never reweight at the close."""
        out = np.full((len(self.funds), 5), np.nan)
        aum = np.full(len(self.funds), np.nan)
        states, reasons, clocks, fund_rows, memberships = [], [], [], [], []
        prior = self.previous
        known = np.array(
            [clock is not None and clock <= session.open_utc for clock in prior.clocks]
        )
        day, prior_day = session.date.isoformat(), previous_session.date.isoformat()
        sizes = None
        if len(self.shares) and all(
            row and row.known_at <= session.open_utc for row in self.shares
        ):
            with np.errstate(over="ignore", invalid="ignore"):
                sizes = prior.data[:, 3] * np.array(
                    [row.shares for row in self.shares], dtype=float
                )
        for i, fund in enumerate(self.funds):
            identity = fund.entity_id
            members = self.groups[identity]
            reason = None
            small = identity == "fund:IWM"
            if not len(members):
                reason = "NO_ELIGIBLE_CONSTITUENT"
            elif not known[members].all():
                reason = "PRIOR_CLOSE_UNAVAILABLE"
            elif small:
                if sizes is None:
                    reason = "SHARE_COUNT_UNAVAILABLE_AT_OPEN"
                elif not np.all(np.isfinite(sizes) & (sizes > 0)):
                    reason = "INVALID_CAPITALIZATION"
                else:
                    count = (3 * len(members) + 9) // 10
                    members = np.sort(np.argsort(sizes, kind="stable")[:count])
            weights_id = f"{self.world}/{identity}/{POLICY}/{day}"
            formed = reason is None
            if formed and records:
                for member in members:
                    listing = self.listings[member].entity_id
                    memberships.append(
                        {
                            "world_id": self.world,
                            "portfolio_id": identity,
                            "listing_id": listing,
                            "effective_from": day,
                            "effective_to": effective_to,
                            "session_index": session.index,
                            "known_at": stamp(session.open_utc),
                            "weight_policy_id": POLICY,
                            "weight": 1.0 / len(members),
                            "weights_ref": weights_id,
                            "previous_close_ref": source_id(
                                self.world, listing, PRICE_BASIS, prior_day
                            ),
                            "previous_close": float(prior.data[member, 3]),
                            "share_input_ref": self.shares[member].source_id if small else None,
                            "reason_code": "PRIOR_CAP_BOTTOM_30_PERCENT"
                            if small
                            else "ACTIVE_EQUAL_WEIGHT",
                        }
                    )
            simple = None
            clock = None
            state = MISSING
            if reason is None:
                if not np.isfinite(self.nav[i]):
                    reason = "PREVIOUS_NAV_UNAVAILABLE"
                elif not np.isfinite(frame.data[members, 3]).all():
                    reason = "CONSTITUENT_BAR_UNAVAILABLE"
                else:
                    try:
                        prices, simple, amount = portfolio_step(
                            self.nav[i],
                            prior.data[members, 3],
                            frame.data[members, :4],
                            np.full(len(members), 1.0 / len(members)),
                        )
                    except ObservationError:
                        state, reason = INVALID, "NUMERIC_PORTFOLIO_DOMAIN"
                    else:
                        clock = max(
                            session.close_utc + FUND_DELAY,
                            self.last_clock[i],
                            *(frame.clocks[n] for n in members),
                        )
                        state = AVAILABLE
                        out[i, :4] = prices
                        aum[i] = amount
            self.nav[i] = out[i, 3]
            self.last_clock[i] = clock
            states.append(state)
            reasons.append(reason)
            clocks.append(clock)
            if records:
                base = {
                    "world_id": self.world,
                    "fund_id": identity,
                    "mic": session.mic,
                    "session_index": session.index,
                    "session_date": day,
                    "previous_session_date": prior_day,
                    "basis_id": FUND_BASIS,
                    "currency": "USD",
                    "range_kind": RANGE_KIND,
                    "return_basis": RETURN_BASIS,
                    "available_at": stamp(clock),
                    "status": state,
                    "reason_code": reason,
                    "policy_id": POLICY,
                    "units": UNITS,
                    "flow": 0,
                    "flow_status": AVAILABLE,
                    "volume": None,
                    "volume_status": "NOT_APPLICABLE",
                    "weights_ref": weights_id if formed else None,
                    "simple_return": simple,
                }
                if state == AVAILABLE:
                    base.update(
                        dict(
                            zip(("open", "high", "low", "nav"), map(float, out[i, :4]), strict=True)
                        )
                    )
                    base["close"] = base["nav"]
                    base["aum"] = float(aum[i])
                else:
                    base.update(dict.fromkeys(("open", "high", "low", "close", "nav", "aum")))
                fund_rows.append(base)
        self.previous = frame
        return (
            PriceFrame(out, tuple(states), tuple(reasons), tuple(clocks)),
            aum,
            fund_rows,
            memberships,
        )
