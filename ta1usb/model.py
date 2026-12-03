"""Describe SDK commands and validate their arguments before invoking the driver."""

import ast
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG = json.loads((ROOT / "ta1usb/catalog.json").read_text(encoding="utf-8"))
CONSTANTS = json.loads((ROOT / "ta1usb/constants.json").read_text(encoding="utf-8"))


class DeviceError(RuntimeError):
    """An error from the library, driver, or device state."""


def number(value, platform=None):
    """Parse decimal, 0x-prefixed hex, SDK names, or flags joined with |."""
    if isinstance(value, bool):
        raise ValueError("A boolean is invalid for a numeric parameter")
    if isinstance(value, int):
        return value
    if not isinstance(value, str):
        raise ValueError("Expected an integer or an SDK constant name")
    value = value.strip()
    constants = CONSTANTS[platform or ("windows" if sys.platform == "win32" else "linux")]
    if re.fullmatch(r"[+-]?[0-9]+", value):
        return int(value, 10)
    try:
        node = ast.parse(value, mode="eval").body
    except SyntaxError as exc:
        raise ValueError(f"Invalid number: {value}") from exc

    def walk(item):
        if isinstance(item, ast.Constant) and type(item.value) is int:
            return item.value
        if isinstance(item, ast.Name) and item.id in constants:
            return constants[item.id]
        if isinstance(item, ast.BinOp) and isinstance(item.op, ast.BitOr):
            return walk(item.left) | walk(item.right)
        if isinstance(item, ast.UnaryOp) and isinstance(item.op, ast.USub):
            return -walk(item.operand)
        raise ValueError(f"Unknown number or constant: {value}")

    return walk(node)


def words(value, platform=None):
    if isinstance(value, str):
        value = [v for v in re.split(r"[,;\s]+", value.strip()) if v]
    if not isinstance(value, (tuple, list)):
        raise ValueError("Data must be a list of 16-bit words")
    result = [number(v, platform) for v in value]
    if not 0 <= len(result) <= 64 or any(not 0 <= v <= 65535 for v in result):
        raise ValueError("Expected 0 to 64 words in the range 0 to 65535")
    return result


def bounded(value, low, high, label):
    if not low <= value <= high:
        raise ValueError(f"{label} must be between {low} and {high}; got {value}")
    return value


def duration(value):
    result = float(value)
    if not math.isfinite(result) or not 0 < result <= 86400:
        raise ValueError("Duration must be greater than 0 and at most 86400 seconds")
    return result


def validate(command, params, platform=None):
    if command not in CATALOG:
        raise ValueError(f"Unknown command: {command}")
    spec = CATALOG[command]
    # Accept both Python-style underscores and CLI-style hyphens.
    params = {str(k).replace("_", "-"): v for k, v in params.items()}
    expected = {p["name"] for p in spec["params"]}
    if set(params) != expected:
        missing, extra = expected - params.keys(), params.keys() - expected
        raise ValueError(f"Invalid parameters for {command}. Missing: {sorted(missing)}. Unexpected: {sorted(extra)}.")
    out = {}
    for p in spec["params"]:
        key = p["name"]
        if p["type"] == "words":
            out[key] = words(params[key], platform)
        else:
            v = number(params[key], platform)
            out[key] = bounded(v, -2147483648 if p["type"] == "i32" else 0,
                               2147483647 if p["type"] == "i32" else 65535, key)
    canonical = spec.get("alias", command)
    if "addr" in out:
        bounded(out["addr"], 0, 31 if canonical.startswith("rt") else 63, "Word address")
    if "sub-addr" in out:
        bounded(out["sub-addr"], 1, 30, "Data subaddress")
    if canonical == "rtdefaddress":
        bounded(out["address"], 0, 30, "Remote terminal address")
    if canonical == "bcdefbus":
        bounded(out["bus"], 0, 1, "Bus")
    if "dir" in out and out["dir"] not in (0, 0x400):
        raise ValueError("Direction must be RT_RECEIVE (0) or RT_TRANSMIT (0x400)")
    if spec.get("special") == "block":
        count = out.get("length", len(out.get("data", [])))
        limit = 32 if canonical.startswith("rt") else 64
        bounded(count, 0, limit, "Word count")
        if out["addr"] + count > limit:
            raise ValueError(f"The block extends past the {limit}-word region")
    if spec.get("special") == "flags":
        bounded(out["flag-min"], 1, 30, "First subaddress")
        bounded(out["flag-max"], 1, 30, "Last subaddress")
        if "data" in out and len(out["data"]) != max(0, out["flag-max"] - out["flag-min"] + 1):
            raise ValueError("The flag count does not match the subaddress range")
    return out


def decode_monitor(buffer, count):
    """Parse the MT_Func.pdf layout: status, two timer words, then message words."""
    result, offset = [], 0
    if not 0 <= count <= len(buffer) // 3:
        raise DeviceError("The driver returned an invalid monitor message count")
    for _ in range(count):
        if offset + 3 > len(buffer):
            raise DeviceError("Truncated monitor message header")
        status = buffer[offset]
        length = (status >> 10) & 0x3F
        end = offset + 3 + length
        if end > len(buffer):
            raise DeviceError("Monitor message exceeds the buffer bounds")
        raw = list(buffer[offset:end])
        result.append({"status": status, "timer": (buffer[offset+1] << 16) | buffer[offset+2],
                       "data": raw[3:], "raw": raw})
        offset = end
    return result
