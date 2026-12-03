"""Install AgenticSkills plugin/collection bundles.

Some AgenticSkills entries are bundles without a single SKILL.md:
dotnet-aspnet, dotnet-template-engine (dotnet/skills plugins) and ui-skills
(4 skills from ibelick/skills; upstream moved them out of ibelick/ui-skills
in Nov 2026). Each installs as one folder with a generated index SKILL.md
plus the upstream sub-skills nested beneath it. Idempotent: re-running
refreshes the three bundles in place.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))

import installer  # noqa: E402
import quiet as quiet_frontmatter  # noqa: E402

DEST = Path.home() / ".agents" / "skills"
CACHE = Path.home() / "AppData" / "Local" / "Temp" / "agenticskills-repos"

BUNDLES = [
    {"slug": "dotnet-aspnet", "repo": "dotnet/skills",
     "plugin": "plugins/dotnet-aspnetcore",
     "categories": ["backend"],
     "description": ("ASP.NET Core web development skills: middleware, "
                     "endpoints, real-time communication, API patterns, "
                     "OpenTelemetry, and Minimal API patterns.")},
    {"slug": "dotnet-template-engine", "repo": "dotnet/skills",
     "plugin": "plugins/dotnet-template-engine",
     "categories": ["productivity"],
     "description": ("NET Template Engine skills for dotnet new: create "
                     "projects, discover templates, inspect parameters, "
                     "author and publish custom templates.")},
]


def run(*args: str, cwd: Path | None = None, timeout: int = 300) -> str:
    proc = subprocess.run(list(args), cwd=str(cwd) if cwd else None,
                          capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError(f"{' '.join(args)}: {(proc.stderr or '')[:200]}")
    return proc.stdout or ""


def index_md(slug: str, description: str, subs: list[str], source: str) -> str:
    lines = ["---", f"name: {json.dumps(slug)}",
             f"description: {json.dumps(description)}",
             'license: "unknown"', "---", "",
             f"# {slug} (skill bundle)", "",
             "Upstream ships this entry as several sub-skills, not one "
             "SKILL.md. This generated index makes the bundle loadable; "
             "the original sub-skills are nested below, each with its own "
             "SKILL.md. Prefer loading a sub-skill directly when you know "
             "which one you need.", "",
             f"Source: {source}", "", "## Sub-skills", ""]
    for sub in subs:
        lines.append(f"- `{sub}` — see `{sub}/SKILL.md`")
    lines.append("")
    return "\n".join(lines)


def install_bundle(slug: str, src_dir: Path, subskills: list[str],
                   description: str, source: str, categories: list[str],
                   manifest: installer.Manifest, owned: set) -> dict:
    folder = installer.pick_folder(DEST, slug, manifest, owned)
    owned.add(folder)
    target = DEST / folder
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(src_dir, target)
    md_text = index_md(slug, description, subskills, source)
    md_text, qs = quiet_frontmatter.ensure_quiet(md_text, slug, description)
    (target / "SKILL.md").write_text(md_text, encoding="utf-8")
    files = sum(1 for _ in target.rglob("*") if _.is_file())
    (target / ".skillget.json").write_text(json.dumps({
        "slug": slug, "name": slug, "source": source,
        "license": "unknown", "categories": categories,
        "installed_at": installer.utcnow(), "tool": "skillget",
        "tool_version": "1.0.0", "via": "agenticskills-bundle",
        "skill_md": "generated-index",
        "quiet": qs not in {"already", "unparsed"},
        "resources_failed": [],
    }, indent=2), encoding="utf-8")
    manifest.mark(slug, status="ok", name=slug, folder=folder,
                  source=source, license="unknown", categories=categories,
                  skill_md="generated-index", files=files + 1,
                  resource_failures=[], path=str(target), quiet=True,
                  via="agenticskills-bundle")
    return {"slug": slug, "status": "ok", "folder": folder,
            "subskills": len(subskills)}


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    manifest = installer.Manifest(ROOT / "data" / "manifest.json")
    owned = {e.get("folder") for e in manifest.data["skills"].values()
             if e.get("folder")}
    for bundle in BUNDLES:
        repo_dir = CACHE / bundle["repo"].replace("/", "__")
        run("git", "-C", str(repo_dir), "sparse-checkout", "set",
            bundle["plugin"])
        run("git", "-C", str(repo_dir), "checkout")
        skills_dir = repo_dir / bundle["plugin"] / "skills"
        subs = sorted(p.name for p in skills_dir.iterdir()
                      if p.is_dir() and (p / "SKILL.md").exists())
        import tempfile
        stage = Path(tempfile.mkdtemp(prefix="bundle-"))
        for sub in subs:
            shutil.copytree(skills_dir / sub, stage / sub)
        res = install_bundle(
            bundle["slug"], stage, subs, bundle["description"],
            f"https://github.com/{bundle['repo']}/tree/main/"
            f"{bundle['plugin']}", bundle["categories"], manifest, owned)
        print(res, flush=True)
        shutil.rmtree(stage, ignore_errors=True)
    # ui-skills: 4 skills from ibelick/skills (moved out of
    # ibelick/ui-skills in Nov 2026).
    repo_dir = CACHE / "ibelick__skills"
    if not (repo_dir / ".git").exists():
        run("git", "clone", "--depth", "1", "--filter=blob:none",
            "--no-checkout", "https://github.com/ibelick/skills.git",
            str(repo_dir), timeout=600)
    subs = ["baseline-ui", "fixing-accessibility", "fixing-metadata",
            "fixing-motion-performance"]
    run("git", "-C", str(repo_dir), "sparse-checkout", "init", "--cone")
    run("git", "-C", str(repo_dir), "sparse-checkout", "set",
        *(f"skills/{s}" for s in subs))
    run("git", "-C", str(repo_dir), "checkout")
    import tempfile
    flat = Path(tempfile.mkdtemp(prefix="bundle-flat-"))
    for sub in subs:
        shutil.copytree(repo_dir / "skills" / sub, flat / sub)
    res = install_bundle(
        "ui-skills", flat, subs,
        "Opinionated, evolving constraints to guide agents when "
        "building frontend interfaces.",
        "https://github.com/ibelick/skills (skills moved from "
        "ibelick/ui-skills Nov 2026)", ["web-development"],
        manifest, owned)
    print(res, flush=True)
    shutil.rmtree(flat, ignore_errors=True)
    manifest.save()
    failures_path = ROOT / "data" / "agenticskills-failures.json"
    if failures_path.exists():
        failures = json.loads(failures_path.read_text(encoding="utf-8"))
        for slug in ("dotnet-aspnet", "dotnet-template-engine", "ui-skills"):
            entry = manifest.get(slug)
            if entry and entry.get("status") == "ok":
                failures.pop(slug, None)
        failures_path.write_text(json.dumps(failures, indent=2),
                                 encoding="utf-8")
    print("bundles done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
