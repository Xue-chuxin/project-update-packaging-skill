#!/usr/bin/env python3
"""Validate project update package conventions."""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import sys
import zipfile
from pathlib import Path, PurePosixPath

DEFAULT_EXCLUDES = [
    ".git/**",
    ".git",
    "node_modules/**",
    "node_modules",
    "vendor/**",
    "vendor",
    ".env",
    ".env*",
    "update-packages/**",
    "update-packages",
    ".DS_Store",
    "*.log",
    "logs/**",
    "log/**",
    ".cache/**",
    "cache/**",
    ".pytest_cache/**",
    ".mypy_cache/**",
    "__pycache__/**",
    "tmp/**",
    "temp/**",
    ".tmp/**",
    "coverage/**",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def is_excluded(rel: str) -> bool:
    for pattern in DEFAULT_EXCLUDES:
        if fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(PurePosixPath(rel).name, pattern):
            return True
        if pattern.endswith("/**") and (rel == pattern[:-3] or rel.startswith(pattern[:-3] + "/")):
            return True
    return False


def zip_names(zip_path: Path) -> list[str]:
    with zipfile.ZipFile(zip_path) as zf:
        return [name for name in zf.namelist() if not name.endswith("/")]


def read_checksums(path: Path) -> dict[str, str]:
    checksums = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        digest, name = parts
        checksums[name.strip()] = digest.strip()
    return checksums


def validate(args: argparse.Namespace) -> int:
    errors: list[str] = []
    project_root = Path(args.project_root).resolve()
    release_dir = Path(args.release_dir).resolve()
    expected_parent = project_root / "update-packages"
    try:
        release_dir.relative_to(expected_parent)
    except ValueError:
        errors.append(f"release dir must be under update-packages/: {release_dir}")

    manifest_path = release_dir / "manifest.json"
    checksums_path = release_dir / "checksums.sha256"
    if not manifest_path.exists():
        errors.append("missing manifest.json")
    if not checksums_path.exists():
        errors.append("missing checksums.sha256")
    if errors:
        print("\n".join(f"ERROR: {e}" for e in errors), file=sys.stderr)
        return 1

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"ERROR: invalid manifest.json: {exc}", file=sys.stderr)
        return 1

    packages = manifest.get("packages", {})
    files_zip_name = packages.get("files") or f"files-{manifest.get('release_id', release_dir.name)}.zip"
    sql_zip_name = packages.get("sql") or f"sql-{manifest.get('release_id', release_dir.name)}.zip"
    files_zip = release_dir / files_zip_name
    sql_zip = release_dir / sql_zip_name
    for path in [files_zip, sql_zip]:
        if not path.exists():
            errors.append(f"missing package zip: {path.name}")

    checksums = read_checksums(checksums_path)
    for name, path in [(files_zip_name, files_zip), (sql_zip_name, sql_zip), ("manifest.json", manifest_path)]:
        if path.exists():
            expected = checksums.get(name)
            if not expected:
                errors.append(f"checksums.sha256 missing entry for {name}")
            elif expected != sha256_file(path):
                errors.append(f"checksum mismatch for {name}")

    files_names = zip_names(files_zip) if files_zip.exists() else []
    sql_names = zip_names(sql_zip) if sql_zip.exists() else []
    all_names = files_names + sql_names
    root_name = project_root.name

    for name in all_names:
        pure = PurePosixPath(name)
        if pure.is_absolute() or ".." in pure.parts:
            errors.append(f"zip entry must be project-root-relative and safe: {name}")
        if name.startswith(root_name + "/"):
            errors.append(f"zip entry appears to include the project directory instead of using project root as package root: {name}")
        if is_excluded(name):
            errors.append(f"excluded path must not be packaged: {name}")
        if name.startswith("docs/") and not (name.startswith("docs/specs/") or name.startswith("docs/update-notes/")):
            errors.append(f"docs files must be under docs/specs/ or docs/update-notes/: {name}")

    for name in files_names:
        if name.lower().endswith(".sql"):
            errors.append(f"SQL file found in files package; SQL must be separate: {name}")
    for name in sql_names:
        if not name.lower().endswith(".sql"):
            errors.append(f"non-SQL file found in SQL package: {name}")

    manifest_files = sorted(entry.get("path") for entry in manifest.get("files", []) if isinstance(entry, dict))
    manifest_sql = sorted(entry.get("path") for entry in manifest.get("sql", []) if isinstance(entry, dict))
    if sorted(files_names) != manifest_files:
        errors.append("files zip entries do not match manifest.files")
    if sorted(sql_names) != manifest_sql:
        errors.append("sql zip entries do not match manifest.sql")

    has_update_note = any(name.startswith("docs/update-notes/") for name in files_names)
    if not has_update_note:
        errors.append("release must include an update/deployment note under docs/update-notes/")

    if sql_names:
        sql_plan_name = packages.get("sql_plan") or "sql-execution-plan.md"
        sql_plan = release_dir / sql_plan_name
        if not sql_plan.exists():
            errors.append("SQL package exists but sql-execution-plan.md is missing")
        else:
            text = sql_plan.read_text(encoding="utf-8")
            if "执行顺序" not in text:
                errors.append("SQL execution plan must include 执行顺序")
            if "回滚" not in text and "rollback" not in text.lower():
                errors.append("SQL execution plan must include 回滚说明/rollback")
            forbidden = ["TODO", "TBD", "待补充"]
            if any(token in text for token in forbidden):
                errors.append("SQL execution plan contains TODO/TBD/待补充; complete 执行顺序 and 回滚说明 before validation")
            for sql_path in sql_names:
                if sql_path not in text:
                    errors.append(f"SQL execution plan does not mention SQL file: {sql_path}")
            expected = checksums.get(sql_plan_name)
            if expected and expected != sha256_file(sql_plan):
                errors.append(f"checksum mismatch for {sql_plan_name}")
            if not expected:
                errors.append(f"checksums.sha256 missing entry for {sql_plan_name}")

    if errors:
        print("\n".join(f"ERROR: {e}" for e in errors), file=sys.stderr)
        return 1
    print(f"OK: update package is valid: {release_dir}")
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Validate project update package conventions.")
    p.add_argument("--project-root", default=".", help="Project root; default: current directory.")
    p.add_argument("--release-dir", required=True, help="Release directory under update-packages/<release-id>.")
    return p


if __name__ == "__main__":
    raise SystemExit(validate(parser().parse_args()))
