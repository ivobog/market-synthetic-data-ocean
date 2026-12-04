"""Run the tested laboratory procedure entirely through the installed wheel."""

from pathlib import Path
from tempfile import TemporaryDirectory

from compatibility_case import LOCK, REVISION
from laboratory_case import build

from sdo.lab.contracts import read
from sdo.lab.runner import execute


def main():
    with TemporaryDirectory() as directory:
        root, protocol, entries = build(Path(directory), worlds=1)
        datasets = [entry[0].name for entry in entries]
        args = (root, protocol.name, datasets, REVISION, LOCK)
        partial = execute(*args, illustrative=True, max_new=1)
        assert partial["status"] == "PARTIAL"
        complete = execute(*args, illustrative=True)
        report, _ = read(complete["report"], "report")
        assert complete["new_score_units"] == 8
        assert report["status"] == "COMPLETE"
        assert report["access_mode"] == "trusted-illustrative"
        assert report["profile_certified"] is False
        assert execute(*args, illustrative=True)["report"] == complete["report"]
    print("SDO06A_LAB_WHEEL_SMOKE frozen protocol, interrupted resume, evaluation and replay")


if __name__ == "__main__":
    main()
