"""Install Emil Kowalski's AI-for-UI skills into ~/.agents/skills.

Source: https://github.com/emilkowalski/skills (catalog: https://aiforui.dev/skills)
Follows skillget conventions: never overwrite a folder it does not own for that
slug (-tm suffix on collision), quiet frontmatter, .skillget.json provenance,
and manifest entries keyed by canonical skill id.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))

import installer  # noqa: E402
import quiet as quiet_frontmatter  # noqa: E402
import requests  # noqa: E402

REPO = "emilkowalski/skills"
BRANCH = "main"
DEST = Path.home() / ".agents" / "skills"
MANIFEST_PATH = ROOT / "data" / "manifest.json"

SKILL_IDS = [
    # Before you build
    "animation-vocabulary", "pick-ui-library", "prototype", "ask-emil",
    # Building the interface
    "emil-design-eng", "animate", "choreograph", "apple-design",
    "gestures", "mobile-native",
    # Refining and reviewing
    "animation-performance", "break-ui", "fix-layout-shift",
    "review-animations",
    # Whole app
    "find-animation-opportunities", "improve-animations",
    "remove-animations",
    # Other
    "animate-expo", "ask-sonner", "learn-taste",
    # In the repo but not on the aiforui.dev/skills page
    "write-swift",
]

WORKFLOWS = {
    "build-something-new.md": "https://aiforui.dev/build-something-new.md",
    "existing-app.md": "https://aiforui.dev/existing-app.md",
}


def sparse_clone() -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="aiforui-"))
    run = lambda *a: subprocess.run(a, cwd=tmp, check=True, capture_output=True, text=True)  # noqa: E731
    run("git", "clone", "--depth", "1", "--filter=blob:none", "--sparse",
        f"https://github.com/{REPO}.git", "repo")
    run("git", "-C", "repo", "sparse-checkout", "set", "skills")
    return tmp / "repo" / "skills"


def install_one(src: Path, slug: str, manifest: installer.Manifest, owned: set) -> dict:
    md_src = src / "SKILL.md"
    if not md_src.is_file():
        return {"slug": slug, "status": "error", "error": "no SKILL.md upstream"}
    folder = installer.pick_folder(DEST, slug, manifest, owned)
    owned.add(folder)
    target = DEST / folder
    if target.exists():
        # pick_folder only returns an existing path when it already belongs
        # to this slug: refresh in place.
        shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(src, target)
    md_text = (target / "SKILL.md").read_text(encoding="utf-8")
    name = slug
    try:
        head = md_text.split("---", 2)
        for line in head[1].splitlines() if len(head) > 2 else []:
            if line.startswith("name:"):
                name = line.split(":", 1)[1].strip().strip("'\"")
    except Exception:
        pass
    new_text, qs = quiet_frontmatter.ensure_quiet(md_text, name, "")
    (target / "SKILL.md").write_text(new_text, encoding="utf-8")
    files = sum(1 for _ in target.rglob("*") if _.is_file())
    (target / ".skillget.json").write_text(json.dumps({
        "slug": slug,
        "name": name,
        "source": f"https://github.com/{REPO}/tree/{BRANCH}/skills/{slug}",
        "github": f"https://github.com/{REPO}",
        "license": "MIT",
        "categories": ["design"],
        "installed_at": installer.utcnow(),
        "tool": "skillget",
        "tool_version": "1.0.0",
        "skill_md": "raw",
        "quiet": qs not in {"already", "unparsed"},
        "resources_failed": [],
    }, indent=2), encoding="utf-8")
    manifest.mark(slug, status="ok", name=name, folder=folder,
                  source=f"https://github.com/{REPO}/tree/{BRANCH}/skills/{slug}",
                  license="MIT", categories=["design"], skill_md="raw",
                  files=files + 1, resource_failures=[],
                  path=str(target), quiet=True)
    return {"slug": slug, "status": "ok", "folder": folder}


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    DEST.mkdir(parents=True, exist_ok=True)
    print("cloning emilkowalski/skills (sparse: skills/) ...")
    skills_dir = sparse_clone()
    available = sorted(p.name for p in skills_dir.iterdir() if p.is_dir())
    print(f"upstream skill dirs: {len(available)}")
    manifest = installer.Manifest(MANIFEST_PATH)
    owned = {e.get("folder") for e in manifest.data["skills"].values() if e.get("folder")}
    results = []
    for slug in SKILL_IDS:
        res = install_one(skills_dir / slug, slug, manifest, owned)
        results.append(res)
        print(f"  {slug}: {res['status']}"
              + (f" -> {res['folder']}" if res.get("folder") else "")
              + (f" ({res['error']})" if res.get("error") else ""))
    missing = [s for s in available if s not in SKILL_IDS]
    if missing:
        print(f"upstream dirs not on aiforui.dev/skills page (skipped): {missing}")
    wf_dir = DEST / "emilkowalski-workflows"
    wf_dir.mkdir(exist_ok=True)
    for fname, url in WORKFLOWS.items():
        try:
            r = requests.get(url, timeout=60)
            r.raise_for_status()
            (wf_dir / fname).write_bytes(r.content)
            print(f"  workflow {fname}: ok ({len(r.content)} bytes)")
        except Exception as e:
            print(f"  workflow {fname}: FAIL {e}")
    (wf_dir / ".skillget.json").write_text(json.dumps({
        "slug": "emilkowalski-workflows",
        "name": "emilkowalski-workflows",
        "source": "https://aiforui.dev/skills",
        "github": f"https://github.com/{REPO}",
        "license": "MIT",
        "categories": ["design"],
        "installed_at": installer.utcnow(),
        "tool": "skillget",
        "tool_version": "1.0.0",
        "note": "workflow docs, not a skill (no SKILL.md)",
    }, indent=2), encoding="utf-8")
    manifest.save()
    ok = sum(1 for r in results if r["status"] == "ok")
    print(f"installed {ok}/{len(results)} skills -> {DEST}")
    return 0 if ok == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
