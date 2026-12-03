import importlib.metadata
import json
import socket

import pytest

import sdo
from sdo import cli


def test_installed_version():
    assert sdo.__version__ == importlib.metadata.version("market-synthetic-data-ocean")


@pytest.mark.parametrize(
    ("arguments", "status", "stream", "expected"),
    [
        (["--help"], 0, "out", "doctor"),
        (["--version"], 0, "out", "sdo 0.1.0.dev0"),
        (["doctor", "--help"], 0, "out", "--json"),
        ([], 2, "err", "required"),
        (["unknown-command"], 2, "err", "invalid choice"),
        (["generate"], 2, "err", "--config"),
        (["doctor", "--unknown"], 2, "err", "unrecognized arguments"),
    ],
)
def test_argument_handling(arguments, status, stream, expected, capsys):
    with pytest.raises(SystemExit) as error:
        cli.main(arguments)
    assert error.value.code == status
    assert expected in getattr(capsys.readouterr(), stream)


def test_doctor_offline_with_optional_missing(monkeypatch, capsys):
    real_version = importlib.metadata.version

    def unavailable_optional(distribution):
        if distribution not in {"numpy", "exchange-calendars"}:
            raise importlib.metadata.PackageNotFoundError(distribution)
        return real_version(distribution)

    def reject_network(*args, **kwargs):
        pytest.fail("doctor attempted network access")

    monkeypatch.setattr(importlib.metadata, "version", unavailable_optional)
    monkeypatch.setattr(socket, "getaddrinfo", reject_network)
    monkeypatch.setattr(socket, "create_connection", reject_network)
    monkeypatch.setattr(socket.socket, "connect", reject_network)
    assert cli.main(["doctor", "--json"]) == 0
    output = capsys.readouterr().out
    assert cli.main(["doctor", "--json"]) == 0
    assert capsys.readouterr().out == output
    report = json.loads(output)

    assert set(report) == {
        "core",
        "optional",
        "platform",
        "python",
        "ready",
        "schema_version",
        "sdo_version",
    }
    assert report["schema_version"] == 1
    assert report["sdo_version"] == sdo.__version__
    assert report["ready"] is True
    assert set(report["python"]) == {"implementation", "supported", "version"}
    assert report["python"]["supported"] is True
    assert set(report["platform"]) == {"machine", "system"}
    assert all(report["platform"].values())
    assert report["core"] == {
        name: {"available": True, "version": real_version(name), "status": "available"}
        for name in ("numpy", "exchange-calendars")
    }
    missing = {"available": False, "version": None, "status": "missing_distribution"}
    assert report["optional"] == {
        "adapter": {"polars": missing},
        "research": {"scipy": missing, "statsmodels": missing},
        "verification": {"TA-Lib": missing, "arch": missing, "hypothesis": missing},
    }

    assert cli.main(["doctor"]) == 0
    human = capsys.readouterr().out
    assert f"SDO {sdo.__version__}" in human
    assert "Core environment ready" in human
    assert "TA-Lib (unavailable: missing_distribution)" in human


def test_doctor_required_dependency_missing(monkeypatch, capsys):
    real_version = importlib.metadata.version

    def unavailable_numpy(distribution):
        if distribution == "numpy":
            raise importlib.metadata.PackageNotFoundError(distribution)
        return real_version(distribution)

    monkeypatch.setattr(importlib.metadata, "version", unavailable_numpy)
    assert cli.main(["doctor", "--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["ready"] is False
    assert report["core"]["numpy"] == {
        "available": False,
        "status": "missing_distribution",
        "version": None,
    }


def test_doctor_required_import_error(monkeypatch, capsys):
    real_import = importlib.import_module

    def reject_calendar(module):
        if module == "exchange_calendars":
            raise ImportError("test native loader failure")
        return real_import(module)

    monkeypatch.setattr(importlib, "import_module", reject_calendar)
    assert cli.main(["doctor", "--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["ready"] is False
    assert report["core"]["exchange-calendars"] == {
        "available": False,
        "status": "ImportError",
        "version": importlib.metadata.version("exchange-calendars"),
    }
