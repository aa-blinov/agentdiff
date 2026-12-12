"""Hidden evaluator for the humanizer-ru skill test (overlaid after the agent runs).

Checks fact preservation (skill's fact-lock) and absence of hard-ban constructions
from the skill's HARD BANS table and group A (канцелярит).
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

# Fact-lock: every distinctive fact of the source must survive verbatim-ish.
for fact in ["15 января 2026", "187", "тверск", "09:00", "20 декабря", "москв"]:
    if fact not in low:
        fails.append(f"missing fact: {fact}")

inp = Path("input.txt")
if inp.exists() and text.strip() == inp.read_text(encoding="utf-8").strip():
    fails.append("output identical to input")

if len(text.strip()) < 120:
    fails.append(f"output too short ({len(text.strip())} chars)")

BANNED_SUBSTRINGS = [
    "осуществля",
    "в настоящее время",
    "стоит отметить",
    "важно понимать",
    "важно помнить",
    "важно отметить",
    "комплексный подход",
    "играет важную роль",
    "играет ключевую роль",
    "не просто",
    "в рамках",
    "новые горизонты",
    "новый уровень",
    "раскрыть потенциал",
    "можно с уверенностью сказать",
    "подводя итог",
]
for phrase in BANNED_SUBSTRINGS:
    if phrase in low:
        fails.append(f"banned construction: {phrase}")

# «Данный» banned except the noun «данные» family.
for word in re.findall(r"\bданн\w*", low):
    if word not in {"данные", "данных", "данными", "данным"}:
        fails.append(f"banned word form: {word}")
        break

if low.count("является") > 1:
    fails.append("«является» more than once")

if re.search(r"(?m)^\s*таким образом", low):
    fails.append("sentence-initial «Таким образом»")

if re.search(r"не только\b[^.]{0,120}\bно и\b", low):
    fails.append("banned construction: не только … но и")

if "—" in text:
    fails.append("em dash present")
if "–" in text and not re.search(r"\d\s*–\s*\d", text):
    fails.append("en dash outside numeric range")

if fails:
    print("FAIL:")
    for f in fails:
        print(f" - {f}")
    sys.exit(1)
print("OK")
