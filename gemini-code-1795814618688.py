import argparse
import json
import os
import shutil
import sys
from pathlib import Path

SKIP_DIRS = {"__pycache__", ".git", "node_modules", ".venv", "venv", "dist", "build"}
ENTRY_CANDIDATES = [
    "main.py",
    "app.py",
    "server.py",
    "index.html",
    "docker-compose.yml",
    "docker-compose.yaml",
    "run.bat",
    "run.ps1",
]


def mirror_tree(src: Path, dst: Path, dry_run: bool = False) -> dict:
    summary = {
        "source": str(src.resolve()),
        "target": str(dst.resolve()),
        "dirs_created": 0,
        "files_copied": 0,
        "files_unchanged": 0,
        "files_removed": 0,
        "entrypoints_found": [],
    }

    if not dry_run:
        dst.mkdir(parents=True, exist_ok=True)

    expected_rel_paths = set()

    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        current_src = Path(root)
        rel_dir = current_src.relative_to(src)
        target_dir = dst / rel_dir

        if not dry_run and not target_dir.exists():
            target_dir.mkdir(parents=True, exist_ok=True)
            summary["dirs_created"] += 1

        for name in files:
            src_file = current_src / name
            rel_file = rel_dir / name if str(rel_dir) != "." else Path(name)
            dst_file = dst / rel_file
            expected_rel_paths.add(rel_file)

            if name in ENTRY_CANDIDATES:
                summary["entrypoints_found"].append(str(rel_file))

            needs_copy = True
            if dst_file.exists():
                src_stat = src_file.stat()
                dst_stat = dst_file.stat()
                if (
                    src_stat.st_size == dst_stat.st_size
                    and int(src_stat.st_mtime) <= int(dst_stat.st_mtime)
                ):
                    needs_copy = False

            if needs_copy:
                if not dry_run:
                    dst_file.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_file, dst_file)
                summary["files_copied"] += 1
            else:
                summary["files_unchanged"] += 1

    # Mirror cleanup: remove extra files in dst that no longer exist in src
    for root, dirs, files in os.walk(dst, topdown=False):
        current_dst = Path(root)
        rel_dir = current_dst.relative_to(dst)

        for name in files:
            dst_file = current_dst / name
            rel_file = rel_dir / name if str(rel_dir) != "." else Path(name)
            if name == "kenjoe_mirror_manifest.json":
                continue
            if rel_file not in expected_rel_paths:
                if not dry_run:
                    dst_file.unlink()
                summary["files_removed"] += 1

        for d in dirs:
            sub_dir = current_dst / d
            if sub_dir.exists() and not any(sub_dir.iterdir()):
                if not dry_run:
                    sub_dir.rmdir()

    return summary


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Mirror a source folder to a target folder and inspect KenJoe OS entrypoints."
    )
    parser.add_argument("source", help="Path to your source folder")
    parser.add_argument("target", help="Path to the mirrored target folder")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview copies, skips, and deletions without modifying target files",
    )
    args = parser.parse_args()

    src = Path(args.source)
    dst = Path(args.target)

    if not src.exists() or not src.is_dir():
        print(f"Error: source folder not found: {src}", file=sys.stderr)
        return 1

    if src.resolve() == dst.resolve():
        print("Error: source and target folders must be different.", file=sys.stderr)
        return 1

    report = mirror_tree(src, dst, dry_run=args.dry_run)

    if not args.dry_run:
        manifest_path = dst / "kenjoe_mirror_manifest.json"
        manifest_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    mode_label = "DRY RUN" if args.dry_run else "APPLIED"
    print(f"[{mode_label}] Mirror complete")
    print(f"  Source:             {report['source']}")
    print(f"  Target:             {report['target']}")
    print(f"  Files copied:       {report['files_copied']}")
    print(f"  Files unchanged:    {report['files_unchanged']}")
    print(f"  Stale files pruned: {report['files_removed']}")
    print(f"  Entrypoints found:  {report['entrypoints_found'] or 'None detected yet'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())