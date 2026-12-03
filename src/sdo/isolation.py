"""OS-enforced read-only access to a copied public dataset."""

import ctypes
import os
import platform
import sys

from ._contracts import canonical_json, strict_json


class IsolationUnavailable(RuntimeError):
    """No supported process restriction is available on this host."""


class _PathRule(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("allowed_access", ctypes.c_uint64), ("parent_fd", ctypes.c_int32)]


def restrict_to(root):
    """Restrict this newly launched worker before it loads any input rows."""
    if sys.platform != "linux" or platform.machine().lower() not in {"aarch64", "x86_64"}:
        raise IsolationUnavailable("No supported Landlock scoring boundary on this platform")
    libc = ctypes.CDLL(None, use_errno=True)
    libc.syscall.restype = ctypes.c_long
    libc.prctl.argtypes = [ctypes.c_int, *([ctypes.c_ulong] * 4)]
    create, add, restrict = 444, 445, 446
    abi = libc.syscall(create, ctypes.c_void_p(), ctypes.c_size_t(0), 1)
    if abi < 1:
        raise IsolationUnavailable(
            f"Kernel Landlock ABI is unavailable (errno {ctypes.get_errno()})"
        )
    access = ctypes.c_uint64((1 << (13 + min(2, abi - 1))) - 1)
    rules = libc.syscall(create, ctypes.byref(access), ctypes.c_size_t(ctypes.sizeof(access)), 0)
    if rules < 0:
        raise IsolationUnavailable(f"Cannot create Landlock rules (errno {ctypes.get_errno()})")
    try:
        handle = os.open(root, os.O_PATH | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            rule = _PathRule((1 << 2) | (1 << 3), handle)
            if libc.syscall(add, rules, 1, ctypes.byref(rule), 0) != 0:
                raise IsolationUnavailable("Cannot add the public-only Landlock rule")
        finally:
            os.close(handle)
        if libc.prctl(38, 1, 0, 0, 0) != 0 or libc.syscall(restrict, rules, 0) != 0:
            raise IsolationUnavailable("Cannot enforce no-new-privileges and Landlock")
    finally:
        os.close(rules)
    return abi


def probe(root):
    """Separate audit worker. No private paths are passed to the scoring worker."""
    from pathlib import Path

    plan = strict_json(sys.stdin.buffer.read())
    abi = restrict_to(root)
    results = []
    for action, operand in plan:
        path = Path(operand)
        try:
            if action == "list":
                list(path.iterdir())
            else:
                with path.open("rb") as stream:
                    stream.read(1)
        except PermissionError:
            results.append("DENIED")
        except OSError:
            results.append("UNVERIFIED")
        else:
            results.append("ALLOWED")
    sys.stdout.buffer.write(canonical_json({"abi": abi, "results": results}))
