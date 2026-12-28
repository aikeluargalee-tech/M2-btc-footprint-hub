"""Neutrality scanner enforcing zero standalone judgement or direction words (matching M1)."""

from __future__ import annotations

import re
from typing import Any

FORBIDDEN_RE = re.compile(
    r"\b(buy|sell|bullish|bearish|verdict|signal|long_buildup|short_buildup|accumulate|distribute)\b",
    re.IGNORECASE,
)


def scan_neutrality(obj: Any, path: str = "$") -> list[tuple[str, list[str]]]:
    """Recursively scan dict keys and string values for forbidden judgement words."""
    violations: list[tuple[str, list[str]]] = []
    if isinstance(obj, str):
        hits = sorted({m.group(0).lower() for m in FORBIDDEN_RE.finditer(obj)})
        if hits:
            violations.append((path, hits))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            key_str = str(k)
            khits = sorted({m.group(0).lower() for m in FORBIDDEN_RE.finditer(key_str)})
            if khits:
                violations.append((f"{path}.{key_str}[key]", khits))
            violations.extend(scan_neutrality(v, f"{path}.{key_str}"))
    elif isinstance(obj, (list, tuple)):
        for i, item in enumerate(obj):
            violations.extend(scan_neutrality(item, f"{path}[{i}]"))
    return violations
