"""Reinstall manifest-ok skills whose folders vanished from disk.

Unlike `crawl` (which needs a category catalog), this works directly from the
manifest: for every `ok` entry whose `<dest>/<folder>/SKILL.md` is absent, it
re-fetches the TypingMind detail payload and reinstalls into the recorded
folder. Already-present skills are skipped. Folders are never deleted.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))

import github_fetch  # noqa: E402,F401
import installer  # noqa: E402
import tm_catalog  # noqa: E402

DATA = ROOT / "data"
LOGS = ROOT / "logs"
MANIFEST_PATH = DATA / "manifest.json"
DEFAULT_DEST = Path.home() / ".agents" / "skills"


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def missing_skills(manifest: installer.Manifest, dest: Path) -> list[str]:
    out = []
    for slug, entry in manifest.data["skills"].items():
        if entry.get("status") != "ok":
            continue
        folder = entry.get("folder")
        md = dest / folder / "SKILL.md" if folder else None
        if not md or not md.exists() or md.stat().st_size == 0:
            out.append(slug)
    return out


def process_one(slug: str, folder: str, dest: Path, build: str,
                resource_workers: int) -> dict:
    try:
        detail = tm_catalog.fetch_detail(slug, build)
    except LookupError:
        return {"slug": slug, "folder": folder, "status": "not_found",
                "error": "detail 404 (removed from site?)"}
    except Exception as e:
        return {"slug": slug, "folder": folder, "status": "error",
                "error": f"Detail: {type(e).__name__}: {e}"}
    return installer.install_skill(
        detail, dest, folder=folder, resource_workers=resource_workers,
        quiet=True,
    )


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    p = argparse.ArgumentParser(prog="reinstall_missing",
                                description="Reinstall manifest-ok skills missing from disk.")
    p.add_argument("--dest", default=str(DEFAULT_DEST))
    p.add_argument("--manifest", default=str(MANIFEST_PATH))
    p.add_argument("--workers", type=int, default=12)
    p.add_argument("--resource-workers", type=int, default=3)
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)

    dest = Path(args.dest).expanduser().resolve()
    manifest = installer.Manifest(Path(args.manifest))
    missing = missing_skills(manifest, dest)
    log(f"destination: {dest}")
    log(f"missing: {len(missing)} of {len(manifest.data['skills'])} manifest entries")
    if args.limit:
        missing = missing[: args.limit]
    if args.dry_run:
        for slug in missing[:25]:
            print(f"  {slug}")
        return 0
    if not missing:
        log("nothing to do")
        return 0

    backup = Path(args.manifest).with_suffix(".pre-repair.json")
    shutil.copy2(args.manifest, backup)
    log(f"manifest backup: {backup}")

    build = tm_catalog.discover_build_id()
    log(f"buildId={build}")
    LOGS.mkdir(parents=True, exist_ok=True)

    started = time.monotonic()
    done = 0
    counts: dict[str, int] = {}
    errors: list[tuple[str, str]] = []
    folders = {s: (manifest.get(s) or {}).get("folder") or s for s in missing}
    try:
        with cf.ThreadPoolExecutor(max_workers=args.workers) as ex:
            futures = {ex.submit(process_one, s, folders[s], dest, build,
                                 args.resource_workers): s for s in missing}
            for fut in cf.as_completed(futures):
                slug = futures[fut]
                try:
                    res = fut.result()
                except Exception as e:
                    res = {"slug": slug, "folder": folders[slug],
                           "status": "error", "error": f"worker: {e}"}
                done += 1
                status = res.get("status", "error")
                counts[status] = counts.get(status, 0) + 1
                if status == "ok":
                    payload = {k: v for k, v in res.items() if k != "slug"}
                    manifest.mark(res["slug"], **payload)
                else:
                    manifest.mark(slug, status=status,
                                  error=res.get("error", ""),
                                  folder=folders[slug])
                    errors.append((slug, res.get("error", "")))
                if done % 20 == 0 or done == len(missing):
                    manifest.save()
                    elapsed = time.monotonic() - started
                    rate = done / elapsed if elapsed else 0
                    eta = (len(missing) - done) / rate if rate else 0
                    log(f"{done}/{len(missing)} ({done / len(missing) * 100:.1f}%) "
                        f"{rate:.2f}/s eta {eta / 60:.1f}m | {counts}")
    except KeyboardInterrupt:
        log("interrupted; saving manifest")
    finally:
        manifest.save()

    log(f"finished in {(time.monotonic() - started) / 60:.1f}m | {counts}")
    for slug, err in errors[:10]:
        log(f"  {slug}: {err}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
