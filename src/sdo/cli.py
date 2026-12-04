"""Offline command-line checks for the SDO installation."""

import argparse
import importlib
import importlib.metadata
import importlib.util
import json
import platform
import sys

from . import __version__

CORE = (("numpy", "numpy"), ("exchange-calendars", "exchange_calendars"))
OPTIONAL = {
    "research": (("scipy", "scipy"), ("statsmodels", "statsmodels")),
    "verification": (("arch", "arch"), ("TA-Lib", "talib"), ("hypothesis", "hypothesis")),
    "adapter": (("polars", "polars"),),
}


def dependency(distribution, module, *, required):
    try:
        version = importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        return {"available": False, "version": None, "status": "missing_distribution"}

    if required:
        try:
            importlib.import_module(module)
        except Exception as exc:
            # Report broken native imports without exposing local environment paths.
            return {"available": False, "version": version, "status": type(exc).__name__}
    elif importlib.util.find_spec(module) is None:
        return {"available": False, "version": version, "status": "missing_module"}

    return {"available": True, "version": version, "status": "available"}


def environment():
    core = {name: dependency(name, module, required=True) for name, module in CORE}
    optional = {
        group: {name: dependency(name, module, required=False) for name, module in packages}
        for group, packages in OPTIONAL.items()
    }
    supported_python = sys.version_info[:2] == (3, 12)
    return {
        "schema_version": 1,
        "sdo_version": __version__,
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
            "supported": supported_python,
        },
        "platform": {"system": platform.system(), "machine": platform.machine()},
        "core": core,
        "optional": optional,
        "ready": supported_python and all(entry["available"] for entry in core.values()),
    }


def describe(name, entry):
    version = entry["version"]
    if entry["available"]:
        return f"{name} {version} (available)"
    if version is None:
        return f"{name} (unavailable: {entry['status']})"
    return f"{name} {version} (unavailable: {entry['status']})"


def print_environment(report):
    python = report["python"]
    target = report["platform"]
    support = "supported" if python["supported"] else "unsupported"
    print(f"SDO {report['sdo_version']}")
    print(f"Python {python['version']} ({python['implementation']}, {support})")
    print(f"Platform {target['system']} {target['machine']}")
    print("Core dependencies (import checked)")
    for name, entry in report["core"].items():
        print(f"  {describe(name, entry)}")
    for group, packages in report["optional"].items():
        print(f"Optional {group} dependencies (installation checked)")
        for name, entry in packages.items():
            print(f"  {describe(name, entry)}")
    print("Core environment ready" if report["ready"] else "Core environment unavailable")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="sdo", description="Market Synthetic Data Ocean")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    doctor = commands.add_parser("doctor", help="Check the local SDO installation")
    doctor.add_argument("--json", action="store_true", help="Print a machine-readable report")
    from .core_cli import dispatch, register
    from .lab.cli import dispatch as lab_dispatch
    from .lab.cli import register as register_lab

    register(commands)
    register_lab(commands)
    options = parser.parse_args(argv)
    if options.command != "doctor":
        try:
            if options.command == "lab":
                print(json.dumps(lab_dispatch(options), indent=2, sort_keys=True))
                return 0
            return dispatch(options)
        except (ValueError, OSError, RuntimeError) as exc:
            parser.exit(2, f"sdo: {exc}\n")

    report = environment()
    if options.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print_environment(report)
    return 0 if report["ready"] else 1
