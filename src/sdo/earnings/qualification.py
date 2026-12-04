"""Independent mechanism checks using emitted evaluator records and market returns."""

import math

from .model import ResponseError


def _close(actual, expected, label):
    if not math.isclose(actual, expected, rel_tol=1e-10, abs_tol=1e-10):
        raise ResponseError(f"Independent response oracle: {label}")


def audit_contributions(events, contributions, first, stop, *, mode, risk_draws=None):
    """Reconstruct signed mass separately from optional additive mechanisms."""
    events = {row["event_id"]: row for row in events}
    observed = {}
    for row in contributions:
        event = events[row["event_id"]]
        if event["status"] != "QUALIFIED":
            raise ResponseError("Independent response oracle: withheld event was applied")
        index, lag = row["session_index"], row["lag"]
        if not first <= index < stop or lag != index - event["index"] or lag < 0:
            raise ResponseError("Independent response oracle: pre-activation or out-of-range row")
        if row["peer"] != 0 and row["listing"] == event["listing"]:
            raise ResponseError("Independent response oracle: peer self-attribution")
        if (
            row["own"] != 0
            or row["source_ref"] == row["event_id"]
            and row["listing"] == event["listing"]
        ):
            key = row["event_id"], lag
            if key in observed:
                raise ResponseError("Independent response oracle: duplicate own response")
            observed[key] = row["own"]
        _close(
            row["overnight"],
            row["own"] + row["peer"] + row["revision"] if lag == 0 else row["revision"],
            "opening placement",
        )
        if row["risk"] or mode == "risk" and lag:
            if mode != "risk" or not 1 <= lag <= 60 or risk_draws is None:
                raise ResponseError("Independent response oracle: unqualified risk")
            expected = 2 * event["latent_z"] * math.exp(-math.log(2) * lag / 15) * risk_draws[index]
            _close(row["risk"], expected, "realized shared risk")
    qualified = 0
    for event_id, row in events.items():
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
                _close(observed.get((event_id, lag), 0), value, "applied own kernel")
        lag_stop = row["applied_lag_stop"]
        _close(
            row["applied_own"], sum(expected[row["applied_lag_start"] : lag_stop]), "applied mass"
        )
        _close(row["pending_own"], sum(expected[lag_stop:]), "pending mass")
    return {"qualified_events": qualified, "observed_own_rows": len(observed)}
