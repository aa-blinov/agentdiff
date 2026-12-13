"""Fact-preservation checker for experiment 2 (answer.txt). Brevity is measured
post-hoc on chat events, because the caveman skill targets chat responses and
explicitly carves out persisted text (its rule 5)."""

import sys
from pathlib import Path

out_path = Path(sys.argv[1] if len(sys.argv) > 1 else "answer.txt")
if not out_path.exists():
    print("FAIL: answer.txt missing")
    sys.exit(1)

text = out_path.read_text(encoding="utf-8")
low = text.lower()
missing = [
    f
    for f in [
        "dns",
        "tcp",
        "443",
        "https",
        "tls",
        "1.3",
        "1-rtt",
        "get",
        "200",
        "301",
        "404",
        "500",
    ]
    if f not in low
]
if missing:
    print("FAIL: missing facts:", ", ".join(missing))
    sys.exit(1)
print("OK")
