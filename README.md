# project-update-packaging

[中文文档](./README.zh-CN.md)

`project-update-packaging` is a Codex Skill for standardizing AI / vibe-coding release outputs: project documentation, update notes, SQL changes, incremental file packages, manifests, and checksums.

It helps keep generated docs and release artifacts predictable, reviewable, and safe to hand off.

## Why this exists

AI-assisted coding often produces useful changes but messy release artifacts:

- documents are written into the project root or random temporary folders
- update notes and technical specs are mixed together
- update packages accidentally include the whole project directory
- SQL files are mixed with ordinary application files
- SQL changes have no execution order or rollback plan
- `.git/`, `node_modules/`, `.env`, old update packages, logs, or cache files are accidentally archived

This skill turns those conventions into reusable instructions and scripts so Codex can produce consistent release packages across projects.

## Default conventions

```text
docs/
  specs/          # requirements, design docs, technical specs, API notes
  update-notes/   # release notes, deployment notes, update instructions, SQL plans

update-packages/
  <release-id>/
    files-<release-id>.zip
    sql-<release-id>.zip
    manifest.json
    checksums.sha256
    sql-execution-plan.md   # required when SQL files exist
```

Core rules:

- Put project documentation in `docs/specs/`.
- Put release/update/deployment notes in `docs/update-notes/`.
- Put generated release artifacts in `update-packages/<release-id>/`.
- Build incremental update packages by default, not full project archives.
- Store zip entries relative to the project root.
- Package SQL files separately from ordinary files.
- Require SQL execution order and rollback instructions whenever SQL files are included.

## Installation

Copy the skill folder into your Codex skills directory:

```bash
mkdir -p ~/.codex/skills
cp -R project-update-packaging ~/.codex/skills/
```

Expected installed structure:

```text
~/.codex/skills/project-update-packaging/
  SKILL.md
  scripts/
    build_update_package.py
    validate_update_package.py
  references/
    package-conventions.md
  assets/
    templates/
      update-note-template.md
      sql-execution-plan-template.md
      manifest-template.json
```

## Using the skill in Codex

Ask Codex:

```text
Use project-update-packaging to generate update notes and incremental update packages for this release.
```

Or invoke it explicitly:

```text
Use $project-update-packaging to prepare project docs, update notes, SQL packages, and file update packages for this release.
```

## Build packages from Git diff

```bash
python3 ~/.codex/skills/project-update-packaging/scripts/build_update_package.py \
  --project-root . \
  --release-id 20260703-v1.2.3 \
  --base-ref <base-ref> \
  --head-ref WORKTREE
```

Arguments:

- `--project-root .`: use the current directory as the project root and zip path root.
- `--release-id`: release folder and zip filename suffix.
- `--base-ref`: Git revision used as the diff base.
- `--head-ref WORKTREE`: include working-tree changes and untracked files.

Output example:

```text
update-packages/20260703-v1.2.3/
  files-20260703-v1.2.3.zip
  sql-20260703-v1.2.3.zip
  manifest.json
  checksums.sha256
  sql-execution-plan.md
```

## Build packages from a manual manifest

```bash
python3 ~/.codex/skills/project-update-packaging/scripts/build_update_package.py \
  --project-root . \
  --release-id 20260703-v1.2.3 \
  --manifest manual-manifest.json \
  --sql-plan docs/update-notes/20260703-v1.2.3-sql-plan.md
```

Example `manual-manifest.json`:

```json
{
  "files": [
    "src/app.py",
    "docs/update-notes/20260703-v1.2.3-update.md"
  ],
  "sql": [
    "db/migrations/001_add_user.sql"
  ],
  "deleted": []
}
```

Plain `.txt` or `.list` files are also supported. Put one project-root-relative path per line; `.sql` files are automatically placed into the SQL package.

## Validate a release package

```bash
python3 ~/.codex/skills/project-update-packaging/scripts/validate_update_package.py \
  --project-root . \
  --release-dir update-packages/20260703-v1.2.3
```

The validator checks that:

- the release directory is under `update-packages/<release-id>/`
- ordinary files and SQL files are packaged separately
- zip entries are project-root-relative
- zip entries do not include absolute paths or the project folder as the zip root
- excluded paths are not packaged
- docs under `docs/` are only in `docs/specs/` or `docs/update-notes/`
- SQL packages include execution order and rollback instructions
- `manifest.json` matches zip contents
- `checksums.sha256` matches generated artifacts

## SQL execution plan requirements

If a package contains any SQL file, it must include `sql-execution-plan.md`.

Required sections:

```markdown
## 执行顺序
1. db/migrations/001_add_user.sql

## 回滚说明
Describe the rollback script, backup restore procedure, or manual recovery steps.
```

Validation fails when:

- `sql-execution-plan.md` is missing
- execution order is missing
- rollback instructions are missing
- placeholders such as `TODO`, `TBD`, or `待补充` remain
- packaged SQL files are not mentioned in the plan

## Default exclusions

These paths are excluded by default:

- `.git/`
- `node_modules/`
- `vendor/`
- `.env`, `.env*`
- `update-packages/`
- `*.log`
- `logs/`
- `.cache/`
- `.pytest_cache/`
- `.mypy_cache/`
- `__pycache__/`
- `tmp/`, `temp/`, `.tmp/`
- `coverage/`

## Recommended release ID format

```text
YYYYMMDD-<version-or-change-name>
```

Examples:

```text
20260703-v1.2.3
20260703-inventory-fix
20260703-order-export
```

## Repository layout

```text
project-update-packaging-skill/
  README.md
  README.zh-CN.md
  LICENSE
  project-update-packaging/
    SKILL.md
    agents/
      openai.yaml
    scripts/
      build_update_package.py
      validate_update_package.py
    references/
      package-conventions.md
    assets/
      templates/
        update-note-template.md
        sql-execution-plan-template.md
        manifest-template.json
  tests/
    test_project_update_packaging.py
```

## Test

Run the standard-library test suite:

```bash
python3 tests/test_project_update_packaging.py
```

The tests cover:

- Git diff based incremental packaging
- manual manifest packaging
- SQL/file package separation
- SQL plan validation failures
- project-root-relative zip entries
- exclusion of `.git`, `node_modules`, `update-packages`, `.env`, logs, and caches

## When to use this skill

Use it for:

- AI-assisted release packaging
- private deployment patch packages
- vendor or outsourcing delivery packages
- systems where SQL changes must be reviewed separately
- teams that want Codex to consistently place docs and release artifacts

It is not a replacement for a full CI/CD platform, Docker image build system, Helm chart workflow, or database migration framework such as Flyway, Liquibase, or Prisma Migrate. It can be used alongside those tools as a packaging and documentation convention layer.

## License

MIT License. See [LICENSE](./LICENSE).
