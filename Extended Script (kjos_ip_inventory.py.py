#!/usr/bin/env python3
"""Scan a KenJoe OS directory, compute SHA-256 hashes, and manage/verify an IP inventory JSON."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

DEFAULT_EXCLUDES = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    "node_modules",
    "venv",
    ".venv",
}

CATEGORY_BY_EXT = {
    ".c": "Source Code",
    ".h": "Source Code",
    ".cpp": "Source Code",
    ".hpp": "Source Code",
    ".cc": "Source Code",
    ".rs": "Source Code",
    ".go": "Source Code",
    ".py": "Source Code",
    ".sh": "Source Code",
    ".s": "Source Code",
    ".asm": "Source Code",
    ".md": "Architecture Spec",
    ".rst": "Architecture Spec",
    ".txt": "Architecture Spec",
    ".pdf": "Architecture Spec",
    ".png": "UI/Media Asset",
    ".jpg": "UI/Media Asset",
    ".jpeg": "UI/Media Asset",
    ".svg": "UI/Media Asset",
    ".webp": "UI/Media Asset",
    ".wav": "UI/Media Asset",
    ".ogg": "UI/Media Asset",
}


def compute_file_sha256(file_path: Path, chunk_size: int = 65536) -> str:
    """Compute lowercase hexadecimal SHA-256 digest of a file."""
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def infer_category(rel_path: Path) -> str:
    """Infer IP asset category from file path or extension."""
    parts = {p.lower() for p in rel_path.parts}
    if "docs" in parts or "spec" in parts or "specs" in parts:
        return "Architecture Spec"
    if "assets" in parts or "media" in parts or "themes" in parts:
        return "UI/Media Asset"
    return CATEGORY_BY_EXT.get(rel_path.suffix.lower(), "System Artifact")


def iter_scanned_files(
    root_dir: Path,
    exclude_dirs: set[str],
    include_exts: set[str] | None = None,
) -> Iterable[tuple[Path, str]]:
    """Yield (absolute_path, posix_relative_path) for regular files under root_dir."""
    for path in sorted(root_dir.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel_parts = path.relative_to(root_dir).parts
        if any(part in exclude_dirs for part in rel_parts[:-1]):
            continue
        if include_exts is not None and path.suffix.lower() not in include_exts:
            continue
        yield path, path.relative_to(root_dir).as_posix()


def next_asset_id(existing_ids: set[str], counter_start: int = 1) -> str:
    """Generate the next available KJOS-IP-### identifier."""
    num = counter_start
    while True:
        candidate = f"KJOS-IP-{num:03d}"
        if candidate not in existing_ids:
            existing_ids.add(candidate)
            return candidate
        num += 1


def load_or_create_manifest(
    manifest_path: Path,
    project_name: str,
    primary_creator: str,
) -> dict:
    """Load an existing JSON manifest or initialize a new one."""
    if manifest_path.exists():
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("assets"), list):
            return data

    return {
        "inventory_schema_version": 1,
        "project_name": project_name,
        "primary_creator": primary_creator,
        "audited_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "assets": [],
    }


def update_inventory(
    scan_dir: Path,
    manifest_path: Path,
    project_name: str = "KenJoe OS",
    primary_creator: str = "Joe Solares Castaneda Jr.",
    revision: str = "HEAD",
    exclude_dirs: set[str] | None = None,
    include_exts: set[str] | None = None,
) -> tuple[dict, dict[str, int]]:
    """Scan scan_dir, compute SHA-256 hashes, and add/update entries in manifest_path."""
    if not scan_dir.is_dir():
        raise FileNotFoundError(f"Scan directory does not exist: {scan_dir}")

    excludes = set(DEFAULT_EXCLUDES)
    if exclude_dirs:
        excludes.update(exclude_dirs)

    manifest = load_or_create_manifest(manifest_path, project_name, primary_creator)
    assets: list[dict] = manifest["assets"]

    by_path: dict[str, dict] = {
        str(item.get("module_or_artifact", "")): item
        for item in assets
        if item.get("module_or_artifact")
    }
    used_ids: set[str] = {
        str(item.get("asset_id", ""))
        for item in assets
        if item.get("asset_id")
    }

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    stats = {"added": 0, "updated_hash": 0, "unchanged": 0, "total_scanned": 0}

    for abs_file, rel_posix in iter_scanned_files(scan_dir, excludes, include_exts):
        try:
            if abs_file.resolve() == manifest_path.resolve():
                continue
        except OSError:
            pass

        stats["total_scanned"] += 1
        file_sha256 = compute_file_sha256(abs_file)

        if rel_posix in by_path:
            entry = by_path[rel_posix]
            old_hash = entry.get("sha256_hex", "")
            entry["revision"] = revision
            entry["last_hashed_at_utc"] = now_iso
            if old_hash != file_sha256:
                entry["sha256_hex"] = file_sha256
                entry["previous_sha256_hex"] = old_hash
                stats["updated_hash"] += 1
            else:
                stats["unchanged"] += 1
        else:
            new_entry = {
                "asset_id": next_asset_id(used_ids),
                "module_or_artifact": rel_posix,
                "ip_category": infer_category(Path(rel_posix)),
                "authors": [
                    {
                        "name": primary_creator,
                        "role": "Author",
                    }
                ],
                "revision": revision,
                "sha256_hex": file_sha256,
                "hashed_at_utc": now_iso,
                "publication_status": "Unpublished",
                "first_published_date": None,
                "filing_type": "Copyright (eCO)",
                "filing_status": "Not Filed",
                "filing_reference": None,
                "exclusions_or_licenses": "",
            }
            assets.append(new_entry)
            by_path[rel_posix] = new_entry
            stats["added"] += 1

    manifest["project_name"] = project_name
    manifest["primary_creator"] = primary_creator
    manifest["audited_at_utc"] = now_iso

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest, stats


def verify_inventory(
    scan_dir: Path,
    manifest_path: Path,
    exclude_dirs: set[str] | None = None,
    include_exts: set[str] | None = None,
) -> dict:
    """Verify current files under scan_dir against manifest_path and report drift/missing/untracked."""
    if not scan_dir.is_dir():
        raise FileNotFoundError(f"Scan directory does not exist: {scan_dir}")
    if not manifest_path.exists():
        raise FileNotFoundError(f"Manifest file does not exist: {manifest_path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assets = manifest.get("assets", [])
    if not isinstance(assets, list):
        raise ValueError("Invalid manifest format: 'assets' must be a list.")

    excludes = set(DEFAULT_EXCLUDES)
    if exclude_dirs:
        excludes.update(exclude_dirs)

    scanned_files: dict[str, Path] = {}
    for abs_file, rel_posix in iter_scanned_files(scan_dir, excludes, include_exts):
        try:
            if abs_file.resolve() == manifest_path.resolve():
                continue
        except OSError:
            pass
        scanned_files[rel_posix] = abs_file

    verified: list[dict] = []
    drifted: list[dict] = []
    missing: list[dict] = []
    manifested_paths: set[str] = set()

    for entry in assets:
        asset_id = str(entry.get("asset_id", "UNKNOWN"))
        rel_posix = str(entry.get("module_or_artifact", ""))
        expected_hash = str(entry.get("sha256_hex", "")).lower()
        manifested_paths.add(rel_posix)

        target_file = scanned_files.get(rel_posix)
        if target_file is None or not target_file.is_file():
            missing.append(
                {
                    "asset_id": asset_id,
                    "module_or_artifact": rel_posix,
                    "expected_sha256": expected_hash,
                }
            )
            continue

        actual_hash = compute_file_sha256(target_file)
        if actual_hash != expected_hash:
            drifted.append(
                {
                    "asset_id": asset_id,
                    "module_or_artifact": rel_posix,
                    "expected_sha256": expected_hash,
                    "actual_sha256": actual_hash,
                }
            )
        else:
            verified.append(
                {
                    "asset_id": asset_id,
                    "module_or_artifact": rel_posix,
                    "sha256_hex": actual_hash,
                }
            )

    untracked = sorted(p for p in scanned_files if p not in manifested_paths)

    return {
        "verified_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "manifest": str(manifest_path),
        "scan_dir": str(scan_dir),
        "ok": len(drifted) == 0 and len(missing) == 0,
        "counts": {
            "manifested": len(assets),
            "verified": len(verified),
            "drifted": len(drifted),
            "missing": len(missing),
            "untracked": len(untracked),
        },
        "drifted": drifted,
        "missing": missing,
        "untracked": untracked,
    }


def _add_common_filter_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--scan-dir", type=Path, required=True, help="Directory to scan or verify")
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("audit/kjos_ip_inventory.json"),
        help="Path to JSON IP inventory manifest",
    )
    parser.add_argument(
        "--exclude-dir",
        action="append",
        default=[],
        help="Additional directory name to skip (repeatable)",
    )
    parser.add_argument(
        "--ext",
        action="append",
        default=[],
        help="Optional extension filter like .c or .png (repeatable)",
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Scan, update, and verify a KenJoe OS JSON IP asset inventory manifest."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    scan_cmd = sub.add_parser("scan", help="Scan directory and add/update manifest entries")
    _add_common_filter_args(scan_cmd)
    scan_cmd.add_argument("--project-name", default="KenJoe OS")
    scan_cmd.add_argument("--author", default="Joe Solares Castaneda Jr.")
    scan_cmd.add_argument("--revision", default="KJOS-2026.11-REL")

    verify_cmd = sub.add_parser("verify", help="Verify files against manifest and report drift/missing")
    _add_common_filter_args(verify_cmd)

    return parser.parse_args()


def main() -> int:
    args = parse_args()
    include_exts = {e.lower() if e.startswith(".") else f".{e.lower()}" for e in args.ext} or None

    try:
        if args.command == "scan":
            _, stats = update_inventory(
                scan_dir=args.scan_dir,
                manifest_path=args.manifest,
                project_name=args.project_name,
                primary_creator=args.author,
                revision=args.revision,
                exclude_dirs=set(args.exclude_dir),
                include_exts=include_exts,
            )
            print(
                f"Updated {args.manifest} | scanned={stats['total_scanned']} "
                f"added={stats['added']} updated_hash={stats['updated_hash']} unchanged={stats['unchanged']}"
            )
            return 0

        if args.command == "verify":
            report = verify_inventory(
                scan_dir=args.scan_dir,
                manifest_path=args.manifest,
                exclude_dirs=set(args.exclude_dir),
                include_exts=include_exts,
            )
            print(json.dumps(report, indent=2))
            return 0 if report["ok"] else 2

    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 1


if __name__ == "__main__":
    sys.exit(main())