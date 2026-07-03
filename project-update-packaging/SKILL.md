---
name: project-update-packaging
description: Use when preparing project docs, release/update notes, deployment instructions, SQL changes, file update packages, incremental zips, manifests, checksums, or when vibe coding output must be constrained to docs/ and update-packages/ conventions.
---

# Project Update Packaging

## Core Rule

Treat the current project directory as the package root. Put human-readable project documents in `docs/specs/`, release/deployment notes in `docs/update-notes/`, and generated update packages in `update-packages/`. Package file changes and SQL changes separately.

## Required Layout

```text
docs/
  specs/          # requirements, design, technical docs
  update-notes/   # release notes, update notes, deployment instructions
update-packages/
  <release-id>/
    files-<release-id>.zip
    sql-<release-id>.zip
    manifest.json
    checksums.sha256
    sql-execution-plan.md   # required when SQL exists
```

Read `references/package-conventions.md` when naming, auditing, or explaining release package structure.

## Workflow

1. Identify the project root before writing docs or packages.
2. Put project docs under `docs/specs/`; put update/deployment notes under `docs/update-notes/`.
3. Build an incremental package, not a full project archive, unless the user explicitly asks for full delivery.
4. Preserve paths inside zip files relative to the project root; never include absolute paths or the project folder name as the zip root.
5. Keep `.sql` files out of the file package and put them only in `sql-<release-id>.zip`.
6. When SQL exists, include a completed SQL execution plan with execution order and rollback instructions.
7. Validate before claiming the package is ready.

## Commands

Build from Git diff:

```bash
python3 /path/to/project-update-packaging/scripts/build_update_package.py \
  --project-root . \
  --release-id 20260703-v1.2.3 \
  --base-ref <base-ref> \
  --head-ref WORKTREE
```

Build from a manual manifest:

```bash
python3 /path/to/project-update-packaging/scripts/build_update_package.py \
  --project-root . \
  --release-id 20260703-v1.2.3 \
  --manifest manual-manifest.json \
  --sql-plan docs/update-notes/20260703-v1.2.3-sql-plan.md
```

Validate:

```bash
python3 /path/to/project-update-packaging/scripts/validate_update_package.py \
  --project-root . \
  --release-dir update-packages/20260703-v1.2.3
```

Use templates from `assets/templates/` for update notes, manual manifests, and SQL execution plans.

## Self-Check Before Completion

- `docs/specs/` contains project documentation only.
- `docs/update-notes/` contains release/update/deployment notes.
- `update-packages/<release-id>/` contains all generated package artifacts.
- File and SQL zips are separate.
- Every zip entry is project-root-relative.
- `.git/`, `node_modules/`, `vendor/`, `.env*`, `update-packages/`, logs, and caches are excluded.
- SQL package has a completed execution order and rollback plan.
- `manifest.json` and `checksums.sha256` match package contents.
