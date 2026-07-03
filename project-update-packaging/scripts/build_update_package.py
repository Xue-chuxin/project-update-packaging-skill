#!/usr/bin/env python3
"""Build project-root-relative incremental update packages.

Produces separate file and SQL zip packages under update-packages/<release-id>/.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Iterable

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

SQL_PLAN_TEMPLATE = """# SQL 执行计划

## 执行顺序
TODO: 按真实上线顺序列出 SQL 文件，并标明执行人、目标库、前置备份要求。

{sql_items}

## 回滚说明
TODO: 写明每个 SQL 的回滚脚本、备份恢复方式，或明确说明不可自动回滚及人工处理步骤。
"""


def fail(message: str) -> None:
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def normalize_rel(path: str) -> str:
    path = path.replace("\\", "/").strip()
    if not path:
        fail("empty path in change list")
    pure = PurePosixPath(path)
    if pure.is_absolute() or ".." in pure.parts:
        fail(f"path must be project-root-relative and cannot contain '..': {path}")
    return pure.as_posix().lstrip("./")


def is_excluded(rel_path: str, extra_patterns: Iterable[str] = ()) -> bool:
    rel = normalize_rel(rel_path)
    patterns = list(DEFAULT_EXCLUDES) + [p for p in extra_patterns if p]
    for pattern in patterns:
        pattern = pattern.replace("\\", "/")
        if fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(PurePosixPath(rel).name, pattern):
            return True
        if pattern.endswith("/**") and (rel == pattern[:-3] or rel.startswith(pattern[:-3] + "/")):
            return True
    return False


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def run_git(project_root: Path, args: list[str]) -> str:
    result = subprocess.run(["git", "-C", str(project_root), *args], text=True, capture_output=True)
    if result.returncode != 0:
        fail(f"git command failed: git {' '.join(args)}\n{result.stderr.strip()}")
    return result.stdout


def git_changed_paths(project_root: Path, base_ref: str, head_ref: str) -> tuple[list[str], list[str]]:
    """Return changed existing paths and deleted paths."""
    if head_ref.upper() == "WORKTREE":
        output = run_git(project_root, ["diff", "--name-status", "--diff-filter=ACDMRT", base_ref])
        untracked = run_git(project_root, ["ls-files", "--others", "--exclude-standard"])
        paths: list[str] = []
        deleted: list[str] = []
        for line in output.splitlines():
            if not line.strip():
                continue
            parts = line.split("\t")
            status = parts[0]
            if status.startswith("R") or status.startswith("C"):
                old, new = parts[1], parts[2]
                if status.startswith("R"):
                    deleted.append(normalize_rel(old))
                paths.append(normalize_rel(new))
            elif status.startswith("D"):
                deleted.append(normalize_rel(parts[1]))
            else:
                paths.append(normalize_rel(parts[-1]))
        for line in untracked.splitlines():
            if line.strip():
                paths.append(normalize_rel(line))
        return sorted(set(paths)), sorted(set(deleted))

    output = run_git(project_root, ["diff", "--name-status", "--diff-filter=ACDMRT", base_ref, head_ref])
    paths = []
    deleted = []
    for line in output.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        status = parts[0]
        if status.startswith("R") or status.startswith("C"):
            old, new = parts[1], parts[2]
            if status.startswith("R"):
                deleted.append(normalize_rel(old))
            paths.append(normalize_rel(new))
        elif status.startswith("D"):
            deleted.append(normalize_rel(parts[1]))
        else:
            paths.append(normalize_rel(parts[-1]))
    return sorted(set(paths)), sorted(set(deleted))


def read_manifest(path: Path) -> tuple[list[str], list[str], list[str]]:
    if not path.exists():
        fail(f"manifest not found: {path}")
    if path.suffix.lower() in {".txt", ".list"}:
        values = [line.split("#", 1)[0].strip() for line in path.read_text(encoding="utf-8").splitlines()]
        paths = [normalize_rel(line) for line in values if line]
        sql = [p for p in paths if p.lower().endswith(".sql")]
        files = [p for p in paths if not p.lower().endswith(".sql")]
        return files, sql, []

    data = json.loads(path.read_text(encoding="utf-8"))

    def extract(value) -> list[str]:
        if not value:
            return []
        result = []
        for item in value:
            if isinstance(item, str):
                result.append(normalize_rel(item))
            elif isinstance(item, dict) and "path" in item:
                result.append(normalize_rel(str(item["path"])))
            else:
                fail(f"unsupported manifest item: {item!r}")
        return result

    if isinstance(data, list):
        paths = extract(data)
        sql = [p for p in paths if p.lower().endswith(".sql")]
        files = [p for p in paths if not p.lower().endswith(".sql")]
        return files, sql, []
    if isinstance(data, dict):
        files = extract(data.get("files", []))
        sql = extract(data.get("sql", []))
        paths = extract(data.get("paths", []))
        deleted = extract(data.get("deleted", []))
        for p in paths:
            (sql if p.lower().endswith(".sql") else files).append(p)
        # If callers put SQL under files, still split it correctly.
        all_paths = files + sql
        normalized_sql = sorted(set([p for p in all_paths if p.lower().endswith(".sql")]))
        normalized_files = sorted(set([p for p in all_paths if not p.lower().endswith(".sql")]))
        return normalized_files, normalized_sql, sorted(set(deleted))
    fail("manifest must be a JSON object/list or a .txt/.list path list")


def filter_existing(project_root: Path, paths: Iterable[str], extra_excludes: Iterable[str]) -> tuple[list[str], list[str]]:
    included = []
    excluded = []
    for raw in paths:
        rel = normalize_rel(raw)
        if is_excluded(rel, extra_excludes):
            excluded.append(rel)
            continue
        abs_path = project_root / rel
        if not abs_path.exists():
            excluded.append(rel)
            continue
        if abs_path.is_dir():
            for child in sorted(p for p in abs_path.rglob("*") if p.is_file()):
                child_rel = normalize_rel(child.relative_to(project_root).as_posix())
                if is_excluded(child_rel, extra_excludes):
                    excluded.append(child_rel)
                else:
                    included.append(child_rel)
        else:
            included.append(rel)
    return sorted(set(included)), sorted(set(excluded))


def write_zip(project_root: Path, zip_path: Path, rel_paths: list[str]) -> None:
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in rel_paths:
            zf.write(project_root / rel, rel)


def entry(project_root: Path, rel: str, package: str) -> dict:
    abs_path = project_root / rel
    return {
        "path": rel,
        "package": package,
        "size": abs_path.stat().st_size,
        "sha256": sha256_file(abs_path),
    }


def manifest_display_path(manifest_arg: str | None, project_root: Path) -> str:
    if not manifest_arg:
        return ""
    manifest_path = Path(manifest_arg).resolve()
    try:
        return normalize_rel(manifest_path.relative_to(project_root).as_posix())
    except ValueError:
        return str(manifest_path)


def build(args: argparse.Namespace) -> None:
    project_root = Path(args.project_root).resolve()
    if not project_root.exists():
        fail(f"project root not found: {project_root}")
    release_id = args.release_id.strip()
    if not release_id:
        fail("--release-id is required")
    extra_excludes = args.exclude or []

    if args.manifest:
        manifest_files, manifest_sql, deleted = read_manifest(Path(args.manifest).resolve())
        raw_paths = sorted(set(manifest_files + manifest_sql))
    else:
        if not args.base_ref:
            fail("provide --manifest or --base-ref")
        raw_paths, deleted = git_changed_paths(project_root, args.base_ref, args.head_ref)

    included, excluded = filter_existing(project_root, raw_paths, extra_excludes)
    sql_paths = sorted([p for p in included if p.lower().endswith(".sql")])
    file_paths = sorted([p for p in included if not p.lower().endswith(".sql")])

    release_dir = project_root / "update-packages" / release_id
    release_dir.mkdir(parents=True, exist_ok=True)
    files_zip = release_dir / f"files-{release_id}.zip"
    sql_zip = release_dir / f"sql-{release_id}.zip"
    write_zip(project_root, files_zip, file_paths)
    write_zip(project_root, sql_zip, sql_paths)

    sql_plan_name = None
    if sql_paths:
        sql_plan_name = "sql-execution-plan.md"
        target_plan = release_dir / sql_plan_name
        if args.sql_plan:
            shutil.copyfile(Path(args.sql_plan).resolve(), target_plan)
        else:
            sql_items = "\n".join(f"- TODO: {p}" for p in sql_paths)
            target_plan.write_text(SQL_PLAN_TEMPLATE.format(sql_items=sql_items), encoding="utf-8")

    manifest = {
        "release_id": release_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": {
            "mode": "manifest" if args.manifest else "git-diff",
            "base_ref": args.base_ref,
            "head_ref": args.head_ref,
            "manifest": manifest_display_path(args.manifest, project_root),
        },
        "packages": {
            "files": files_zip.name,
            "sql": sql_zip.name,
            "sql_plan": sql_plan_name,
        },
        "files": [entry(project_root, p, files_zip.name) for p in file_paths],
        "sql": [entry(project_root, p, sql_zip.name) for p in sql_paths],
        "deleted": sorted(set(deleted)),
        "excluded": sorted(set(excluded)),
        "conventions": {
            "docs": "docs/specs/",
            "update_notes": "docs/update-notes/",
            "packages": "update-packages/",
            "paths_are_project_root_relative": True,
            "sql_and_files_are_separate": True,
        },
    }
    (release_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    checksum_lines = []
    for output in [files_zip, sql_zip, release_dir / "manifest.json"]:
        checksum_lines.append(f"{sha256_file(output)}  {output.name}\n")
    if sql_plan_name:
        checksum_lines.append(f"{sha256_file(release_dir / sql_plan_name)}  {sql_plan_name}\n")
    (release_dir / "checksums.sha256").write_text("".join(checksum_lines), encoding="utf-8")

    print(f"Built update package: {release_dir}")
    print(f"Files: {len(file_paths)}; SQL: {len(sql_paths)}; Excluded: {len(excluded)}; Deleted: {len(set(deleted))}")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Build project-root-relative incremental update packages.")
    p.add_argument("--project-root", default=".", help="Project root used as package path root; default: current directory.")
    p.add_argument("--release-id", required=True, help="Release folder/package suffix, e.g. 20260703-v1.2.3.")
    p.add_argument("--base-ref", help="Git base ref for diff mode.")
    p.add_argument("--head-ref", default="HEAD", help="Git head ref for diff mode; use WORKTREE to include working tree and untracked files.")
    p.add_argument("--manifest", help="Manual manifest JSON or .txt/.list path list.")
    p.add_argument("--sql-plan", help="Completed SQL execution/rollback plan to copy into the release directory.")
    p.add_argument("--exclude", action="append", default=[], help="Additional fnmatch exclude pattern; may be repeated.")
    return p


if __name__ == "__main__":
    build(parser().parse_args())
