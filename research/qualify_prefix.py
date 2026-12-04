"""Compare generated treated prices, technical observations and selected compatibility dates."""

import argparse
import itertools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from compatibility_case import generate_fixture  # noqa: E402

from sdo._contracts import canonical_json, strict_json  # noqa: E402
from sdo.compatibility.verification import admit  # noqa: E402
from sdo.earnings.model import Mechanism  # noqa: E402
from sdo.market.records import BARS  # noqa: E402
from sdo.public_data import FUND_BARS, OBS  # noqa: E402

TABLES = (BARS, FUND_BARS, OBS)


def sample(output, population, horizon, indices, *, reverse=False, revision, lock):
    market = []

    def remember(_, __, path, *___):
        market.append(path / "public")

    view = generate_fixture(
        output,
        mechanism=Mechanism.PEAD,
        observe=remember,
        population=population,
        sessions=horizon,
        selected=indices,
        reverse=reverse,
        revision=revision,
        lock=lock,
    )
    return market[0], view


def compare(first, second, horizon, *, local_only=False):
    markers = {}
    for name in TABLES:
        if local_only and name == FUND_BARS:
            continue

        def prefix(file):
            with file.open("rb") as stream:
                for line in stream:
                    row = strict_json(line)
                    if row["session_index"] >= horizon:
                        break
                    if local_only:
                        uid = row.get("listing_id", row.get("entity_id"))
                        if uid is None or not uid.startswith("listing:"):
                            continue
                        if int(uid.split(":")[1][3:]) > 3:
                            continue
                    yield line

        count = 0
        for a, b in itertools.zip_longest(prefix(first[0] / name), prefix(second[0] / name)):
            if a != b:
                raise ValueError(f"Generated prefix diverged for {name} at record {count}")
            count += 1
        if not count:
            raise ValueError("Empty prefix evidence")
        markers[name] = count
    phase_a = admit(first[1])
    phase_b = admit(second[1])
    index = {row["index"]: row for row in phase_b["snapshot_metadata"]}
    compatibility_rows = 0
    for row in phase_a["snapshot_metadata"]:
        if row["index"] >= horizon:
            break
        peer = index[row["index"]]
        base = first[1] / row["prefix"]
        other = second[1] / peer["prefix"]
        for name in ("stock.csv", "stock.jsonl", "etf.csv", "etf.jsonl"):
            if local_only and name.startswith("etf"):
                continue
            aa = (base / name).read_bytes()
            bb = (other / name).read_bytes()
            if local_only:
                bb = b"".join(bb.splitlines(keepends=True)[: len(aa.splitlines())])
            if aa != bb:
                raise ValueError(f"Selected compatibility values diverged for {name}")
            compatibility_rows += len(aa.splitlines()) - int(name.endswith(".csv"))
    return {"market_records": markers, "compatibility_rows": compatibility_rows}


def qualify(output, revision, lock):
    common = {"revision": revision, "lock": lock}
    a = sample(output / "h30", 3, 30, (0, 29), **common)
    b = sample(output / "h60", 3, 60, (0, 29, 59), **common)
    c = sample(output / "h250", 3, 250, (0, 29, 59, 249), **common)
    results = {
        "30_to_60": compare(a, b, 30),
        "60_to_250": compare(b, c, 60),
        "reordered": compare(
            a, sample(output / "reverse", 3, 30, (0, 29), reverse=True, **common), 30
        ),
        "repeated": compare(a, sample(output / "repeat", 3, 30, (0, 29), **common), 30),
        "unrelated_insertion": compare(
            a, sample(output / "wider", 4, 30, (0, 29), **common), 30, local_only=True
        ),
        "scope": "PEAD F0 market and technical records, sampled compatibility dates",
        "checkpoint": "Scoped market checkpoint from 04D; integrated checkpoint pending.",
        "insertion_exception": "Shared fund and relative aggregates may change with the universe.",
    }
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("revision")
    parser.add_argument("lock")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    results = qualify(args.output, args.revision, args.lock)
    (args.output / "prefix.json").write_bytes(canonical_json(results) + b"\n")


if __name__ == "__main__":
    main()
