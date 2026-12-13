"""Analyze experiment 2: chat verbosity (the caveman target) + file facts."""

import json
import re
import sys
from pathlib import Path

EXP = Path(sys.argv[1])
FILLER = [
    "basically",
    "actually",
    "simply",
    "in order to",
    "first of all",
    "it is important to note",
    "hope this helps",
    "let me know",
    "sure",
]


def extract_new_file(patch: str, name: str) -> str | None:
    out, collecting = [], False
    for line in patch.splitlines():
        if line.startswith("+++ b/"):
            collecting = line[6:].strip() == name
            continue
        if line.startswith("diff --git "):
            collecting = False
            continue
        if collecting and line.startswith("+") and not line.startswith("+++"):
            out.append(line[1:])
    return "\n".join(out) if out else None


results = []
for run_dir in sorted((EXP / "runs").iterdir()):
    meta = json.loads((run_dir / "metadata.json").read_text(encoding="utf-8"))
    patch = (run_dir / "changes.patch").read_text(encoding="utf-8", errors="replace")
    events = [
        json.loads(l)
        for l in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
        if l.strip()
    ]
    chat_texts = [
        str(e.get("payload", {}).get("text", ""))
        for e in events
        if e.get("event_type") == "agent_message"
    ]
    chat = "\n".join(chat_texts)
    low = chat.lower()
    answer = extract_new_file(patch, "answer.txt")
    results.append(
        {
            "run": run_dir.name,
            "variant": meta["variant_name"],
            "repeat": meta["repeat_index"],
            "status": meta["status"],
            "duration_s": meta["duration_seconds"],
            "total_tokens": meta.get("total_tokens"),
            "output_tokens": (meta.get("tokens") or {}).get("output_tokens"),
            "skill_in_patch": "skills/caveman/SKILL.md" in patch,
            "chat_messages": len([t for t in chat_texts if t.strip()]),
            "chat_words": len(chat.split()),
            "chat_articles": len(re.findall(r"\b(the|a|an)\b", low)),
            "chat_filler_hits": [f for f in FILLER if re.search(rf"\b{f}\b", low)],
            "answer_words": len(answer.split()) if answer else None,
            "chat_preview": chat[:300],
        }
    )

out = Path(sys.argv[2])
out.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
print(f"wrote {out}")
