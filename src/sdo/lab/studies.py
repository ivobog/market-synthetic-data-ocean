"""Fixed research comparators for SDO-06B. Inputs are admitted cutoff panels."""

from bisect import bisect_left, bisect_right
from math import fsum, log, tanh

from .._contracts import canonical_json, digest

LAGS = tuple(sorted(set(range(21)) | {21, 26, 29, 63, 68}))
A = (
    "a-random",
    "a-close30",
    "a-absolute",
    "a-acceleration",
    "a-persistence",
    "a-combined",
    "a-sector",
    "a-spy",
)
B = ("b-eps", "b-eps-revenue", "b-r6", "b-r6-revision")
A_FIELD = "relative_price_panel"
B_FIELD = "published_earnings_panel"
STUDY_METHODS = {
    **dict.fromkeys(A, (A_FIELD, "USD", "sdo-usd-price-only-panel-v1")),
    **dict.fromkeys(B, (B_FIELD, "USD", "sdo-published-earnings-panel-v1")),
}


def relative_features(panel):
    sector, market, prices = panel
    del sector, market
    marks = {lag: tuple(map(log, levels)) for lag, levels in zip(LAGS, prices, strict=True)}
    strength, acceleration, persistence = [], [], []
    for benchmark in (1, 2):
        relative = {lag: values[0] - values[benchmark] for lag, values in marks.items()}
        rolling = [relative[0] - relative[h] for h in (21, 63)]
        prior = [relative[5] - relative[h + 5] for h in (21, 63)]
        strength.append(fsum(rolling) / 2)
        acceleration.append(fsum(now - was for now, was in zip(rolling, prior, strict=True)) / 10)
        persistence.append(sum(relative[i] > relative[i + 1] for i in range(20)) / 20)
    return {
        "a-close30": prices[0][0] / prices[LAGS.index(29)][0] - 1,
        "a-absolute": fsum(strength) / 2,
        "a-acceleration": fsum(acceleration) / 2,
        "a-persistence": fsum(persistence) / 2,
        "a-sector": strength[0],
        "a-spy": strength[1],
    }


def earnings_features(panel):
    eps, last, revenue, guide, revision, _ = panel

    def anchor(delta, consensus):
        return tanh(delta / max(0.25, abs(consensus)))

    eps_component = anchor(eps - last, last)
    revenue_component = tanh((revenue[0] - revenue[1]) / abs(revenue[1]) / 0.10) if revenue else 0.0
    guide_component = anchor(guide[0][1] - guide[1], guide[1]) if guide else 0.0
    revision_component = anchor(revision[1] - revision[0], guide[1]) if revision else 0.0
    r6 = 0.45 * eps_component + 0.25 * revenue_component + 0.30 * guide_component
    return {
        "b-eps": eps_component,
        "b-eps-revenue": (eps_component + revenue_component) / 2,
        "b-r6": r6,
        "b-r6-revision": 0.9 * r6 + 0.1 * revision_component,
    }


def study_scores(rows, method, cutoff):
    ident = method["id"]
    eligible = [
        (listing, cell[0], list(cell[6])) for listing, cell in rows if cell[1] == "AVAILABLE"
    ]
    if ident == "a-random":
        seed = method["parameters"]["seed"]
        return [
            (listing, int(digest(canonical_json([seed, cutoff, listing])), 16), refs)
            for listing, _, refs in eligible
        ]
    calculate = relative_features if ident in A else earnings_features
    features = [(listing, calculate(panel), refs) for listing, panel, refs in eligible]
    if ident != "a-combined":
        return [(listing, values[ident], refs) for listing, values, refs in features]
    keys = ("a-absolute", "a-acceleration", "a-persistence")
    cross_section = {key: sorted(values[key] for _, values, _ in features) for key in keys}
    denominator = 6 * len(features)
    return [
        (
            listing,
            fsum(
                bisect_left(cross_section[key], values[key])
                + bisect_right(cross_section[key], values[key])
                for key in keys
            )
            / denominator,
            refs,
        )
        for listing, values, refs in features
    ]
