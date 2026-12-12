from __future__ import annotations

import re
from typing import Any

REDACTED = "[REDACTED]"

_PATTERNS = [
    re.compile(r"oc_sk_[A-Za-z0-9_\-]+"),
    re.compile(r"sk-(?:proj-)?[A-Za-z0-9_\-]{16,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9_\-\.=]{10,}", re.IGNORECASE),
    re.compile(r"(?i)(api[_-]?key|secret|password|token)\s*[:=]\s*\S+"),
]

_SECRET_KEYS = (
    "api_key",
    "apikey",
    "secret",
    "password",
    "passwd",
    "token",
    "authorization",
    "credential",
    "private_key",
)


def redact(text: str) -> str:
    out = text
    for pat in _PATTERNS:

        def repl(m: re.Match) -> str:
            s = m.group(0)
            # Preserve "key=..."/Bearer prefix structure, hide only the value part.
            if "=" in s and not s.lower().startswith("bearer"):
                return s.split("=", 1)[0] + "=" + REDACTED
            if s.lower().startswith("bearer"):
                return "Bearer " + REDACTED
            return REDACTED

        out = pat.sub(repl, out)
    return out


def redact_obj(value: Any) -> Any:
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if (
                isinstance(k, str)
                and isinstance(v, str)
                and any(sk in k.lower() for sk in _SECRET_KEYS)
            ):
                out[k] = REDACTED
            else:
                out[k] = redact_obj(v)
        return out
    if isinstance(value, list):
        return [redact_obj(v) for v in value]
    if isinstance(value, str):
        return redact(value)
    return value
