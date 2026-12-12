"""Post-hoc analysis of the skill-test experiment artifacts."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

EXP = Path(sys.argv[1])
SKILL_SCAN = Path(sys.argv[2])  # staged humanizer-ru/scripts/scan.py
CHECKER = Path(sys.argv[3])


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


runs_meta = []
for run_dir in sorted((EXP / "runs").iterdir()):
    meta = json.loads((run_dir / "metadata.json").read_text(encoding="utf-8"))
    patch = (run_dir / "changes.patch").read_text(encoding="utf-8", errors="replace")
    events = [
        json.loads(l)
        for l in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
        if l.strip()
    ]
    raw_events_text = (run_dir / "events.jsonl").read_text(encoding="utf-8")
    used_skill = {
        "scan_py_mentions": raw_events_text.count("scan.py"),
        "skill_md_mentions": raw_events_text.count("SKILL.md"),
        "agents_skills_mentions": raw_events_text.count(".agents/skills"),
    }
    output = extract_new_file(patch, "output.txt")

    scan_score = None
    checker_ok = None
    if output is not None:
        tmp_out = run_dir / "_analysis_output.txt"
        tmp_out.write_text(output, encoding="utf-8")
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        scan_python = shutil.which("python") or sys.executable
        proc = subprocess.run(
            [scan_python, str(SKILL_SCAN), str(tmp_out)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            env=env,
        )
        scan_text = (proc.stdout or "") + (proc.stderr or "")
        score_match = re.search(r"(\d{1,3})\s*/\s*100", scan_text) or re.search(
            r"(?:балл|score)[:\s]*(\d{1,3})", scan_text, re.IGNORECASE
        )
        scan_score = {
            "score": int(score_match.group(1)) if score_match else None,
            "returncode": proc.returncode,
            "head": scan_text.strip().splitlines()[:3],
        }
        chk = subprocess.run(
            [sys.executable, str(CHECKER), str(tmp_out)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            cwd=run_dir,
        )
        checker_ok = chk.returncode == 0
        tmp_out.unlink(missing_ok=True)

    runs_meta.append(
        {
            "run": run_dir.name,
            "variant": meta["variant_name"],
            "repeat": meta["repeat_index"],
            "status": meta["status"],
            "duration_s": meta["duration_seconds"],
            "tokens": meta["total_tokens"],
            "cost_usd": meta["cost_usd"],
            "cost_source": meta["cost_source"],
            "skill_usage_in_events": used_skill,
            "skill_files_in_patch": "skills/humanizer-ru/SKILL.md" in patch,
            "output_chars": len(output) if output else None,
            "checker_pass": checker_ok,
            "skill_scan": scan_score,
            "output_preview": (output[:400] if output else None),
            "verification": meta.get("checks"),
        }
    )

out_path = Path(sys.argv[4]) if len(sys.argv) > 4 else Path("analysis.json")
out_path.write_text(json.dumps(runs_meta, indent=2, ensure_ascii=False), encoding="utf-8")
print(f"wrote {out_path} ({len(runs_meta)} runs)")
