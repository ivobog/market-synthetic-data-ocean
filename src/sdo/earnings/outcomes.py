"""Evaluator-only outcomes from actual generated market paths."""

import math
from bisect import bisect_right
from collections import defaultdict

import numpy as np

from .model import SUPPORT, ResponseError

WINDOWS = (1, 5, 10, 20, 30, 60)


def measure_outcomes(plan, engine, *, block_size=32, benchmark_log_returns=None):
    """Evaluate existing market transitions. A benchmark input is aligned by absolute session."""
    if engine.response is not plan and plan.enabled:
        raise ResponseError("Expected a market path under the same qualified plan")
    first, stop = engine.next_index, engine.config.stop_index
    shape = len(engine.listings), stop - first
    stock = np.empty(shape)
    open_gap = np.zeros(shape) if engine.config.mode == "bars" else None
    background, risk = np.empty(shape), np.zeros(shape)
    slots = {row.entity_id: i for i, row in enumerate(engine.listings)}
    for block in engine.blocks(block_size):
        window = slice(block.indices.start - first, block.indices.stop - first)
        stock[:, window] = block.log_returns
        background[:, window] = (
            block.log_returns if block.background_returns is None else block.background_returns
        )
        if open_gap is not None:
            open_gap[:, window] = np.array([bar.overnight for bar in block.bars]).T
        for day in block.earnings:
            for row in day:
                risk[slots[row.listing], row.session_index - first] += row.risk
    listed = defaultdict(list)
    for event in plan.events:
        listed[event.listing].append(event.start)
    results = []
    for event in plan.events:
        date, listing = event.start, event.listing
        if date < 0 or date >= stop or date < first:
            continue
        line = slots[listing]
        at = date - first
        current = float(stock[line, at])
        post = {}
        for n in WINDOWS:
            reached = date + n < stop
            span = slice(at + 1, at + 1 + n)
            if not reached:
                post[str(n)] = {"status": "RIGHT_CENSORED"}
                continue
            value = math.fsum(stock[line, span])
            base = math.fsum(background[line, span])
            risk_total = math.fsum(risk[line, span])
            benchmark = None
            if benchmark_log_returns is not None and all(
                k in benchmark_log_returns for k in range(date + 1, date + 1 + n)
            ):
                benchmark = math.fsum(
                    benchmark_log_returns[k] for k in range(date + 1, date + 1 + n)
                )
            post[str(n)] = {
                "status": "AVAILABLE",
                "observed_log_return": value,
                "background_log_return": base,
                "total_nonbackground_log_return": value - base,
                "event_original_own_log_return": math.fsum(event.own(k) for k in range(1, n + 1)),
                "risk_attributed_log_return": risk_total,
                "oracle_excluding_risk": value - risk_total,
                "observable_benchmark_log_return": benchmark,
                "observable_excess_log_return": value - benchmark
                if benchmark is not None
                else None,
                "open_entry_log_return": (
                    current - float(open_gap[line, at]) + value if open_gap is not None else None
                ),
            }
        next_slot = bisect_right(listed[listing], date)
        overlaps = sum(index == date for index in listed[listing]) > 1 or (
            next_slot < len(listed[listing]) and listed[listing][next_slot] <= date + SUPPORT
        )
        results.append(
            {
                "event_id": event.packet.event_id,
                "listing_id": listing,
                "first_affected_session": event.packet.first_session,
                "first_index": date,
                "executable_at": event.packet.executable_at.isoformat(),
                "score_status": event.status,
                "observable_z": event.observable_z,
                "day_zero_close_to_close": current,
                "day_zero_background": float(background[line, at]),
                "day_zero_original_own": event.own(0),
                "day_zero_open_entry": current - float(open_gap[line, at])
                if open_gap is not None
                else None,
                "later_or_same_session_own_event_within_60": overlaps,
                "windows": post,
            }
        )
    return tuple(results), stock, background
