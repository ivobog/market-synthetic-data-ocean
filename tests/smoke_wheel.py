"""Exercise the wheel installed in a separate environment with no checkout on sys.path."""

import json
import os
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

NETWORK_GUARD = """
import sys

def prevent_network(event, args):
    if event in {
        "socket.connect", "socket.getaddrinfo", "socket.gethostbyname",
        "socket.gethostbyaddr", "socket.getnameinfo", "socket.sendto",
        "subprocess.Popen", "os.system",
    }:
        raise AssertionError("SDO attempted an external operation: " + event)

sys.addaudithook(prevent_network)
"""


def main():
    scripts = Path(sysconfig.get_path("scripts"))
    distribution = scripts / ("sdo.exe" if os.name == "nt" else "sdo")
    module = [sys.executable, "-m", "sdo"]
    with tempfile.TemporaryDirectory() as directory:
        (Path(directory) / "sitecustomize.py").write_text(NETWORK_GUARD, encoding="utf-8")
        clean = {**os.environ, "PYTHONPATH": directory}

        def run(*args, expected=0):
            completed = subprocess.run(
                args, cwd=directory, env=clean, text=True, capture_output=True, check=False
            )
            assert completed.returncode == expected, completed.stderr
            assert not completed.stderr, completed.stderr
            return completed.stdout

        run(
            sys.executable,
            "-c",
            "import pathlib, sys, sdo; "
            "assert pathlib.Path(sdo.__file__).is_relative_to(sys.prefix)",
        )
        assert "doctor" in run(distribution, "--help")
        assert "doctor" in run(*module, "--help")
        assert run(distribution, "--version") == run(*module, "--version") == "sdo 0.1.0.dev0\n"
        assert "Core environment ready" in run(distribution, "doctor")
        raw = run(distribution, "doctor", "--json")
        assert raw == run(*module, "doctor", "--json")
        report = json.loads(raw)
        assert report["ready"] is True
        assert all(
            not entry["available"]
            for group in report["optional"].values()
            for entry in group.values()
        )
        here = Path(__file__).resolve().parent
        probe = run(
            sys.executable, str(here / "f0_wheel_probe.py"), str(here / "fixtures/f0_example.json")
        )
        assert "F0_WHEEL_SNAPSHOT" in probe
        print(probe.strip())
        rich_probe = run(
            sys.executable,
            str(here / "f4r_wheel_probe.py"),
            str(here / "fixtures/f4r_example.json"),
        )
        assert "F4R_WHEEL_SNAPSHOT" in rich_probe
        print(rich_probe.strip())
        technical_probe = run(sys.executable, str(here / "technical_wheel_probe.py"))
        assert "TECHNICAL_WHEEL_SNAPSHOT" in technical_probe
        print(technical_probe.strip())
        core_probe = run(sys.executable, str(here / "core_wheel_probe.py"))
        assert "CORE_WHEEL_SMOKE" in core_probe
        print(core_probe.strip())
        finance_probe = run(sys.executable, str(here / "finance_wheel_probe.py"))
        assert "FINANCE_WHEEL_SMOKE" in finance_probe
        assert "COMPANY_FINANCE_WHEEL_SMOKE" in finance_probe
        print(finance_probe.strip())
        info_probe = run(sys.executable, str(here / "information_wheel_probe.py"))
        assert "INFORMATION_WHEEL_SMOKE" in info_probe
        print(info_probe.strip())
        earnings_probe = run(sys.executable, str(here / "earnings_wheel_probe.py"))
        assert "EARNINGS_WHEEL_SMOKE" in earnings_probe
        print(earnings_probe.strip())
        compatibility_probe = run(sys.executable, str(here / "compatibility_wheel_probe.py"))
        assert "TVIE_COMPATIBILITY_WHEEL_SMOKE" in compatibility_probe
        print(compatibility_probe.strip())
        blind = run(sys.executable, str(here / "blinded_wheel_probe.py"))
        assert "SDO05A_BLINDED_WHEEL_SMOKE" in blind
        assert "SDO05B_RESEARCH_WHEEL_SMOKE" in blind
        print(blind.strip())
        lab = run(sys.executable, str(here / "lab_wheel_probe.py"))
        assert "SDO06A_LAB_WHEEL_SMOKE" in lab
        print(lab.strip())
    print("Installed wheel smoke passed with a network guard and core-only environment")


if __name__ == "__main__":
    main()
