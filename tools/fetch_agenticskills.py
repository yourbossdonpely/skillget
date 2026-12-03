"""Install AgenticSkillsAgency-indexed skills via git (resumable).

Input : data/agenticskills-map.json  ({slug: {repo, skill_id, ...}})
        data/agenticskills-slugs.json (category tags per slug)
Method: one shallow blob-less clone per repo, locate each wanted SKILL.md,
        install with skillget conventions (never-overwrite, quiet
        frontmatter, .skillget.json provenance, manifest entries).
Output: data/agenticskills-failures.json for anything unresolved.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))

import installer  # noqa: E402
import quiet as quiet_frontmatter  # noqa: E402

DEST = Path.home() / ".agents" / "skills"
MANIFEST_PATH = ROOT / "data" / "manifest.json"
MAP_PATH = ROOT / "data" / "agenticskills-map.json"
SLUGS_PATH = ROOT / "data" / "agenticskills-slugs.json"
FAIL_PATH = ROOT / "data" / "agenticskills-failures.json"
CACHE = Path(tempfile.gettempdir()) / "agenticskills-repos"


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def run(*args: str, cwd: Path | None = None, timeout: int = 300) -> str:
    proc = subprocess.run(list(args), cwd=str(cwd) if cwd else None,
                          capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError(f"{' '.join(args)}: {(proc.stderr or '')[:300]}")
    return proc.stdout or ""


def norm(name: str) -> str:
    return re.sub(r"[-_]+", "-", name.strip().lower())


def frontmatter_name(skill_md: str) -> str:
    try:
        head = skill_md.split("---", 2)
        for line in head[1].splitlines() if len(head) > 2 else []:
            if line.startswith("name:"):
                return line.split(":", 1)[1].strip().strip("'\"")
    except Exception:
        pass
    return ""


def clone_repo(repo: str) -> Path | None:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        return None
    target = CACHE / repo.replace("/", "__")
    if (target / ".git").exists():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        run("git", "clone", "--depth", "1", "--filter=blob:none",
            "--no-checkout",
            f"https://github.com/{repo}.git", str(target), timeout=900)
        return target
    except Exception as e:
        log(f"clone FAIL {repo}: {e}")
        shutil.rmtree(target, ignore_errors=True)
        return None


def skill_md_paths(repo_dir: Path) -> list[str]:
    try:
        out = run("git", "-C", str(repo_dir), "ls-tree", "-r",
                  "--name-only", "HEAD")
    except Exception:
        return []
    return [l for l in (l.strip() for l in out.splitlines())
            if l.lower().endswith("skill.md")]


def locate(repo_dir: Path, skill_id: str, paths: list[str]) -> str | None:
    want = norm(skill_id)
    for p in paths:  # 1. directory-name match
        parent = Path(p).parent.name
        if norm(parent) == want or norm(Path(p).stem) == want:
            return p
    checked = 0  # 2. frontmatter-name scan (capped)
    for p in paths:
        if checked >= 80:
            break
        checked += 1
        try:
            text = run("git", "-C", str(repo_dir), "show", f"HEAD:{p}",
                       timeout=120)
        except Exception:
            continue
        if norm(frontmatter_name(text)) == want:
            return p
    return None


def materialize(repo_dir: Path, dirs: set[str]) -> None:
    run("git", "-C", str(repo_dir), "sparse-checkout", "init", "--cone")
    run("git", "-C", str(repo_dir), "sparse-checkout", "set", *sorted(dirs))
    run("git", "-C", str(repo_dir), "checkout")


def install_one(src: Path, slug: str, skill_id: str, repo: str, subpath: str,
                categories: list[str], manifest: installer.Manifest,
                owned: set) -> dict:
    md_text = (src / "SKILL.md").read_text(encoding="utf-8")
    name = frontmatter_name(md_text) or skill_id or slug
    try:
        branch = run("git", "-C", str(src), "rev-parse",
                     "--abbrev-ref", "HEAD").strip()
    except Exception:
        branch = "HEAD"
    folder = installer.pick_folder(DEST, slug, manifest, owned)
    owned.add(folder)
    target = DEST / folder
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(src, target)
    new_text, qs = quiet_frontmatter.ensure_quiet(
        md_text, name,
        (manifest.get(slug) or {}).get("description", ""))
    (target / "SKILL.md").write_text(new_text, encoding="utf-8")
    files = sum(1 for _ in target.rglob("*") if _.is_file())
    source = f"https://github.com/{repo}/tree/{branch}/{subpath}"
    (target / ".skillget.json").write_text(json.dumps({
        "slug": slug, "name": name, "source": source,
        "github": f"https://github.com/{repo}", "license": "unknown",
        "categories": categories, "installed_at": installer.utcnow(),
        "tool": "skillget", "tool_version": "1.0.0",
        "via": "agenticskills", "skill_md": "raw",
        "quiet": qs not in {"already", "unparsed"},
        "resources_failed": [],
    }, indent=2), encoding="utf-8")
    manifest.mark(slug, status="ok", name=name, folder=folder,
                  source=source, license="unknown", categories=categories,
                  skill_md="raw", files=files + 1, resource_failures=[],
                  path=str(target), quiet=True, via="agenticskills")
    return {"slug": slug, "status": "ok", "folder": folder}


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    mapping: dict = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    slugs_data = json.loads(SLUGS_PATH.read_text(encoding="utf-8"))
    cats: dict[str, list[str]] = {}
    for cat, members in slugs_data["categories"].items():
        for slug in members:
            cats.setdefault(slug, []).append(cat)
    manifest = installer.Manifest(MANIFEST_PATH)
    owned = {e.get("folder") for e in manifest.data["skills"].values()
             if e.get("folder")}
    failures: dict = (json.loads(FAIL_PATH.read_text(encoding="utf-8"))
                       if FAIL_PATH.exists() else {})
    by_repo: dict[str, list[str]] = {}
    skipped_present, skipped_unmapped = 0, 0
    for slug, info in mapping.items():
        entry = manifest.get(slug)
        if entry and entry.get("status") == "ok" and entry.get("folder"):
            md = DEST / entry["folder"] / "SKILL.md"
            if md.exists() and md.stat().st_size > 0:
                skipped_present += 1
                continue
        if not info.get("repo"):
            failures[slug] = {"reason": "unmapped",
                               "detail": info.get("installs", "")}
            skipped_unmapped += 1
            continue
        by_repo.setdefault(info["repo"], []).append(slug)
    log(f"repos: {len(by_repo)} todo-skills: "
        f"{sum(len(v) for v in by_repo.values())} "
        f"skipped-present: {skipped_present} "
        f"skipped-unmapped: {skipped_unmapped}")
    if not by_repo:
        return 0
    DEST.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    done, counts = 0, {}
    started = time.monotonic()
    try:
        for repo, members in sorted(by_repo.items()):
            repo_dir = clone_repo(repo)
            if repo_dir is None:
                for slug in members:
                    failures[slug] = {"reason": "clone-failed",
                                       "repo": repo}
                    counts["clone-failed"] = counts.get("clone-failed", 0) + 1
                continue
            paths = skill_md_paths(repo_dir)
            if not paths:
                for slug in members:
                    failures[slug] = {"reason": "no-SKILL.md-in-repo",
                                       "repo": repo}
                    counts["no-SKILL.md"] = counts.get("no-SKILL.md", 0) + 1
                continue
            wanted: dict[str, str] = {}
            for slug in members:
                found = locate(repo_dir, mapping[slug].get("skill_id") or slug,
                               paths)
                if found:
                    wanted[slug] = found
                else:
                    failures[slug] = {
                        "reason": "skill-id-not-found", "repo": repo,
                        "skill_id": mapping[slug].get("skill_id"),
                        "hint": f"{len(paths)} SKILL.md files in repo"}
                    counts["not-found"] = counts.get("not-found", 0) + 1
            if wanted:
                try:
                    materialize(repo_dir,
                                {str(Path(p).parent) for p in wanted.values()})
                except Exception as e:
                    for slug in wanted:
                        failures[slug] = {"reason": "checkout-failed",
                                           "repo": repo, "detail": str(e)[:200]}
                        counts["checkout-failed"] = counts.get(
                            "checkout-failed", 0) + 1
                    continue
                for slug, rel in wanted.items():
                    try:
                        res = install_one(
                            repo_dir / Path(rel).parent, slug,
                            mapping[slug].get("skill_id") or slug, repo,
                            str(Path(rel).parent).replace("\\", "/"),
                            cats.get(slug, []), manifest, owned)
                        counts[res["status"]] = counts.get(res["status"], 0) + 1
                        failures.pop(slug, None)
                    except Exception as e:
                        failures[slug] = {"reason": "install-error",
                                           "repo": repo, "detail": str(e)[:200]}
                        counts["install-error"] = counts.get(
                            "install-error", 0) + 1
                    done += 1
            manifest.save()
            FAIL_PATH.write_text(json.dumps(failures, indent=2),
                                 encoding="utf-8")
            elapsed = time.monotonic() - started
            log(f"repo done: {repo} | {counts} | {elapsed / 60:.1f}m elapsed")
    except KeyboardInterrupt:
        log("interrupted; saving")
    finally:
        manifest.save()
        FAIL_PATH.write_text(json.dumps(failures, indent=2), encoding="utf-8")
    log(f"finished in {(time.monotonic() - started) / 60:.1f}m | {counts} | "
        f"failures: {len(failures)} -> {FAIL_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
