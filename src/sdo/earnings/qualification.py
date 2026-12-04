"""Independent mechanism checks using emitted evaluator records and market returns."""

import math

from .model import ResponseError


def _close(actual, expected, label):
    if not math.isclose(actual, expected, rel_tol=1e-10, abs_tol=1e-10):
        raise ResponseError(f"Independent response oracle: {label}")


def audit_contributions(events, contributions, first, stop, *, mode, risk_draws=None):
    """Reconstruct signed mass and require every in-range event-level risk contribution."""
    event_by_id = {}
    for event in events:
        event_id = event["event_id"]
        if event_id in event_by_id:
            raise ResponseError("Independent response oracle: duplicate event receipt")
        if mode == "risk" and (event["mechanism"] != mode or event["fraction"] != 1.0):
            raise ResponseError("Independent response oracle: incompatible risk event receipt")
        event_by_id[event_id] = event
    observed = {}
    for row in contributions:
        event_id = row["event_id"]
        event = event_by_id.get(event_id)
        if event is None:
            raise ResponseError("Independent response oracle: unknown contribution event")
        if event["status"] != "QUALIFIED":
            raise ResponseError("Independent response oracle: withheld event was applied")
        index, lag = row["session_index"], row["lag"]
        if (
            type(index) is not int
            or type(lag) is not int
            or not first <= index < stop
            or lag != index - event["index"]
            or lag < 0
        ):
            raise ResponseError("Independent response oracle: pre-activation or out-of-range row")
        if mode == "risk":
            if (row["source_ref"], row["issuer"], row["listing"]) != (
                event_id,
                event["issuer"],
                event["listing"],
            ):
                raise ResponseError(
                    "Independent response oracle: incompatible risk attribution identity"
                )
            if lag > 60 or (lag == 0 and row["risk"] != 0):
                raise ResponseError("Independent response oracle: risk outside post-event support")
            if row["revision"] != 0 or row["peer"] != 0 or row["noise"] != 0 or row["volume"] != 1:
                raise ResponseError(
                    "Independent response oracle: unrelated mechanism in risk attribution"
                )
        elif row["risk"] != 0:
            raise ResponseError("Independent response oracle: unqualified risk")
        if row["peer"] != 0 and row["listing"] == event["listing"]:
            raise ResponseError("Independent response oracle: peer self-attribution")
        if (
            row["own"] != 0
            or row["source_ref"] == row["event_id"]
            and row["listing"] == event["listing"]
        ):
            key = event_id, lag
            if key in observed:
                label = "risk attribution" if mode == "risk" and lag else "own response"
                raise ResponseError(f"Independent response oracle: duplicate {label}")
            observed[key] = row["own"], row["risk"]
        _close(
            row["overnight"],
            row["own"] + row["peer"] + row["revision"] if lag == 0 else row["revision"],
            "opening placement",
        )
    qualified, checked_risk = 0, 0
    for event_id, row in event_by_id.items():
        if row["status"] != "QUALIFIED":
            continue
        qualified += 1
        f, mass, half = row["fraction"], row["original_information"], row["half_life"]
        alpha = math.exp(-math.log(2) / half)
        tail = sum(alpha**power for power in range(60))
        expected = [f * mass] + [(1 - f) * mass * alpha ** (lag - 1) / tail for lag in range(1, 61)]
        _close(sum(expected), mass, "conserved signed information")
        for lag, value in enumerate(expected):
            index = row["index"] + lag
            if first <= index < stop:
                actual = observed.get((event_id, lag))
                _close(actual[0] if actual is not None else 0.0, value, "applied own kernel")
                if mode == "risk" and lag:
                    if actual is None:
                        raise ResponseError(
                            "Independent response oracle: missing risk attribution "
                            f"for {event_id} lag {lag}"
                        )
                    factor = risk_draws.get(index) if risk_draws is not None else None
                    if factor is None or not math.isfinite(factor):
                        raise ResponseError(
                            "Independent response oracle: missing or invalid shared risk draw"
                        )
                    risk = 2 * row["latent_z"] * math.exp(-math.log(2) * lag / 15) * factor
                    _close(actual[1], risk, "realized shared risk")
                    checked_risk += 1
        lag_stop = row["applied_lag_stop"]
        _close(
            row["applied_own"], sum(expected[row["applied_lag_start"] : lag_stop]), "applied mass"
        )
        _close(row["pending_own"], sum(expected[lag_stop:]), "pending mass")
    result = {"qualified_events": qualified, "observed_own_rows": len(observed)}
    if mode == "risk":
        result["checked_risk_rows"] = checked_risk
    return result
