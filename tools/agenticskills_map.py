"""Map AgenticSkills slugs to skills.sh owner/repo@skill-id (resumable).

Reads data/agenticskills-slugs.json (union list), runs `npx skills find` per
slug, records the top-install-count candidate. Output:
data/agenticskills-map.json
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SLUGS_PATH = ROOT / "data" / "agenticskills-slugs.json"
MAP_PATH = ROOT / "data" / "agenticskills-map.json"

CANDIDATE = re.compile(r"^(\S+?/\S+?@\S+)\s+([\d.,]+\s*[KM]?)\s+installs", re.M)


def find_candidates(slug: str) -> list[tuple[str, str]]:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug):
        return [("", f"ERROR: bad slug {slug!r}")]
    try:
        proc = subprocess.run(
            f'npx -y skills@latest find "{slug}"',
            capture_output=True, text=True, timeout=120, cwd=str(ROOT),
            shell=True)
    except Exception as e:
        return [("", f"ERROR: {e}")]
    out = (proc.stdout or "") + "\n" + (proc.stderr or "")
    found = CANDIDATE.findall(out)
    if not found:
        return [("", "ERROR: no candidates")]
    return [(repo_skill.strip(), installs.strip()) for repo_skill, installs in found]


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    slugs = json.loads(SLUGS_PATH.read_text(encoding="utf-8"))["union"]
    mapping: dict = json.loads(MAP_PATH.read_text(encoding="utf-8")) if MAP_PATH.exists() else {}
    todo = [s for s in slugs if s not in mapping]
    print(f"slugs: {len(slugs)}, already mapped: {len(mapping)}, todo: {len(todo)}")
    for i, slug in enumerate(todo, 1):
        cands = find_candidates(slug)
        top_repo, top_installs = cands[0]
        if "@" in top_repo:
            repo, skill_id = top_repo.rsplit("@", 1)
        else:
            repo, skill_id = "", ""
        mapping[slug] = {
            "repo": repo,
            "skill_id": skill_id,
            "installs": top_installs,
            "candidates": [f"{r} ({n})" for r, n in cands[:4]],
        }
        if i % 10 == 0 or i == len(todo):
            MAP_PATH.write_text(json.dumps(mapping, indent=2), encoding="utf-8")
            print(f"{i}/{len(todo)} {slug} -> {top_repo or top_installs}", flush=True)
    MAP_PATH.write_text(json.dumps(mapping, indent=2), encoding="utf-8")
    ok = sum(1 for v in mapping.values() if v.get("repo"))
    print(f"mapped {ok}/{len(mapping)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
