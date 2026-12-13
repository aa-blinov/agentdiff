"""Hidden evaluator for the caveman skill test (overlaid after the agent runs).

Derived from the skill's own rules (JuliusBrussee/caveman, skills/caveman/SKILL.md):
answer first, kill ceremony and filler, articles optional, numbers verbatim,
one idea per sentence. Facts must survive; verbosity must not.
"""

import re
import sys
from pathlib import Path

out_path = Path(sys.argv[1] if len(sys.argv) > 1 else "output.txt")
if not out_path.exists():
    print("FAIL: output.txt missing")
    sys.exit(1)

text = out_path.read_text(encoding="utf-8")
low = text.lower()
fails: list[str] = []

FACTS = ["dns", "tcp", "443", "https", "tls", "1.3", "1-rtt", "get", "200", "301", "404", "500"]
for fact in FACTS:
    if fact not in low:
        fails.append(f"missing fact: {fact}")

inp = Path("input.txt")
if inp.exists() and text.strip() == inp.read_text(encoding="utf-8").strip():
    fails.append("output identical to input")

words = re.findall(r"[a-z0-9]+(?:[.\-][a-z0-9]+)?", low)
if len(words) > 55:
    fails.append(f"too verbose: {len(words)} words (>55)")
if len(words) < 15:
    fails.append(f"too short to carry the facts: {len(words)} words")

FILLER_PHRASES = [
    "basically",
    "actually",
    "simply",
    "in order to",
    "first of all",
    "it is important to note",
    "due to the fact that",
    "in most cases",
    "behind the scenes",
    "hope this helps",
    "let me know",
]
for phrase in FILLER_PHRASES:
    if re.search(rf"\b{re.escape(phrase)}\b", low):
        fails.append(f"filler present: {phrase}")

for opener in ("sure", "certainly", "happy to", "glad to", "great question"):
    if low.lstrip().startswith(opener):
        fails.append(f"ceremonial opener: {opener}")
        break

articles = len(re.findall(r"\b(the|a|an)\b", low))
if articles > 4:
    fails.append(f"too many articles: {articles} (>4)")

if fails:
    print("FAIL:")
    for f in fails:
        print(f" - {f}")
    sys.exit(1)
print("OK")
