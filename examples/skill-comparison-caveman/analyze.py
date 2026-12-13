"""Post-hoc analysis of the caveman experiment: outputs, checker reasons, chat volume."""

import json
import re
import subprocess
import sys
from pathlib import Path

EXP = Path(sys.argv[1])
CHECKER = Path(sys.argv[2])


def extract_new_file(patch: str, name: str) -> str | None:
    lines = patch.splitlines()
    collecting = False
    out: list[str] = []
    for line in lines:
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
    events_text = (run_dir / "events.jsonl").read_text(encoding="utf-8")
    events = [json.loads(l) for l in events_text.splitlines() if l.strip()]
    chat_chars = sum(len(str(e.get("payload", {}).get("text", ""))) for e in events)
    chat_words = sum(len(str(e.get("payload", {}).get("text", "")).split()) for e in events)
    output = extract_new_file(patch, "output.txt")

    checker_tail = None
    out_words = None
    articles = None
    if output is not None:
        tmp = run_dir / "_analysis_output.txt"
        tmp.write_text(output, encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(CHECKER), str(tmp)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        checker_tail = (proc.stdout or proc.stderr or "").strip()
        out_words = len(re.findall(r"[a-z0-9]+(?:[.\-][a-z0-9]+)?", output.lower()))
        articles = len(re.findall(r"\b(the|a|an)\b", output.lower()))
        tmp.unlink(missing_ok=True)

    results.append(
        {
            "run": run_dir.name,
            "variant": meta["variant_name"],
            "repeat": meta["repeat_index"],
            "status": meta["status"],
            "duration_s": meta["duration_seconds"],
            "tokens_input_output": meta.get("tokens"),
            "total_tokens": meta.get("total_tokens"),
            "skill_in_patch": "skills/caveman/SKILL.md" in patch,
            "skill_mentions_in_events": events_text.count("SKILL.md"),
            "caveman_path_mentions": events_text.count(".agents/skills/caveman"),
            "chat_chars": chat_chars,
            "chat_words": chat_words,
            "output_words": out_words,
            "output_articles": articles,
            "checker": checker_tail,
            "output_preview": (output[:500] if output else None),
            "verification": meta.get("checks"),
        }
    )

out_path = Path(sys.argv[3])
out_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
print(f"wrote {out_path}")
