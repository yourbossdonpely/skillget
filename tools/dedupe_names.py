"""Make every skill-root frontmatter `name` unique (resumable, idempotent).

Walks the skill root for skill folders (a folder with SKILL.md whose parent
chain has no other SKILL.md, so nested bundle sub-skills are left alone).
The first folder (sorted) keeps a duplicated name; later duplicates and
missing names are rewritten to a folder-derived unique name with a
line-based frontmatter edit that preserves the rest of the YAML.

Manifest keys (slugs/folders) are untouched; only `name:` lines change.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))

import installer  # noqa: E402

DEFAULT_DEST = Path.home() / ".agents" / "skills"


def skill_roots(dest: Path) -> list[Path]:
    """Folders holding SKILL.md with no SKILL.md in any ancestor folder."""
    roots: list[Path] = []

    def has_md(folder: Path) -> bool:
        return (folder / "SKILL.md").is_file()

    def walk(folder: Path, inside_skill: bool) -> None:
        try:
            kids = sorted(p for p in folder.iterdir()
                          if p.is_dir() and not p.name.startswith(".")
                          and p.name != "node_modules")
        except OSError:
            return
        for kid in kids:
            if has_md(kid):
                if not inside_skill:
                    roots.append(kid)
                walk(kid, True)
            else:
                walk(kid, inside_skill)

    walk(dest, False)
    return sorted(roots)


def split_frontmatter(text: str) -> tuple[list[str] | None, str]:
    """(frontmatter lines without --- fences, rest of file) or (None, text)."""
    stripped = text.lstrip("\ufeff")
    if not stripped.lstrip().startswith("---"):
        return None, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return None, text
    return parts[1].splitlines(), "---".join(parts[2:])


def frontmatter_name(text: str) -> str:
    fm, _ = split_frontmatter(text)
    if fm is None:
        return ""
    for line in fm:
        if line.startswith("name:"):
            return line.split(":", 1)[1].strip().strip("'\"")
    return ""


def guess_description(body: str, fallback: str) -> str:
    for line in body.splitlines():
        line = line.strip()
        if line.startswith("#"):
            line = line.lstrip("#").strip()
        if line and not line.startswith(("<", "!", "[")):
            return line[:200]
    return fallback


def set_name(text: str, new_name: str, folder: str) -> tuple[str, bool]:
    """Return (new text, changed). Never touches anything but the name line."""
    fm, rest = split_frontmatter(text)
    lines = text.splitlines(keepends=True)
    if fm is None:
        desc = guess_description(text, folder).replace('"', "")
        block = f"---\nname: {new_name}\ndescription: {json.dumps(desc)}\n---\n"
        return block + text, True
    out: list[str] = []
    in_fm = False
    fence_seen = 0
    changed = False
    for line in lines:
        if line.strip() == "---":
            fence_seen += 1
            in_fm = fence_seen == 1
            out.append(line)
            if fence_seen == 2 and not changed:
                pass
            continue
        if in_fm and line.startswith("name:") and not changed:
            out.append(f"name: {new_name}\n")
            changed = True
        else:
            out.append(line)
    if not changed:
        # frontmatter exists but has no name line: insert after first fence
        out2: list[str] = []
        inserted = False
        for line in lines:
            out2.append(line)
            if not inserted and line.strip() == "---":
                out2.append(f"name: {new_name}\n")
                inserted = True
        return "".join(out2), True
    return "".join(out), True


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    p = argparse.ArgumentParser(prog="dedupe_names",
                                description="Give every skill root a unique frontmatter name.")
    p.add_argument("--dest", default=str(DEFAULT_DEST))
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--limit", type=int, default=None)
    args = p.parse_args(argv)
    dest = Path(args.dest).expanduser().resolve()
    roots = skill_roots(dest)
    print(f"skill roots: {len(roots)}")

    current: dict[str, str] = {}
    for folder in roots:
        try:
            text = (folder / "SKILL.md").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        current[folder.name if folder.parent == dest else folder.relative_to(dest).as_posix()] = \
            frontmatter_name(text)

    # Deterministic: sorted folder order keeps the first claim to each name.
    used: set[str] = set()
    plan: dict[str, str] = {}
    for folder_key in sorted(current):
        name = current[folder_key]
        if name and name not in used:
            used.add(name)
            continue
        base = installer.safe_skill_name(folder_key.replace("/", "-"), "skill")
        candidate = base
        n = 1
        while candidate in used:
            n += 1
            candidate = f"{base}-{n}"
        used.add(candidate)
        plan[folder_key] = candidate

    missing = sum(1 for k in plan if not current[k])
    print(f"duplicates to rename: {len(plan) - missing}, missing names to add: {missing}")
    items = sorted(plan.items())
    if args.limit:
        items = items[: args.limit]
    if args.dry_run:
        for folder_key, new_name in items[:25]:
            old = current[folder_key] or "(none)"
            print(f"  {folder_key}: {old!r} -> {new_name!r}")
        if len(items) > 25:
            print(f"  ... and {len(items) - 25} more")
        return 0

    renamed = 0
    for folder_key, new_name in items:
        folder = dest / folder_key if "/" in folder_key else dest / folder_key
        md = folder / "SKILL.md"
        try:
            text = md.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            print(f"  SKIP {folder_key}: {e}")
            continue
        if frontmatter_name(text) == new_name:
            continue
        new_text, changed = set_name(text, new_name, folder_key)
        if not changed:
            print(f"  SKIP {folder_key}: edit failed")
            continue
        md.write_text(new_text, encoding="utf-8")
        renamed += 1
        if renamed % 2000 == 0:
            print(f"  ...{renamed}/{len(items)}")
    print(f"renamed: {renamed}/{len(items)}")
    report = {"roots": len(roots), "renamed": renamed,
              "plan": {k: {"old": current[k], "new": v} for k, v in items}}
    (ROOT / "data" / "dedupe-report.json").write_text(
        json.dumps(report, indent=1), encoding="utf-8")
    print("report: data/dedupe-report.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
