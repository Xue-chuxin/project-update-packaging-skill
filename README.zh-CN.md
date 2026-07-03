# project-update-packaging

一个用于约束 AI / vibe coding 输出的通用 Codex Skill，专门规范项目文档、更新说明、SQL 变更和增量更新包的生成位置与打包结构。

## 解决什么问题

在使用 AI 辅助开发时，经常会出现这些问题：

- 文档随意散落在项目根目录或临时目录中
- 更新说明和技术文档混在一起，后续难以查找
- 更新包把整个项目目录直接打进去，路径层级错误
- SQL 文件和普通文件混在同一个压缩包中
- SQL 没有执行顺序、回滚说明或上线检查清单
- `.git/`、`node_modules/`、`.env`、旧更新包等敏感或无关文件被误打包

`project-update-packaging` 的目标是把这些约定沉淀成一个可复用的 Codex Skill，让 AI 在生成文档和更新包时自动遵守统一规范。

## 默认规范

```text
docs/
  specs/          # 需求、设计、技术方案、接口说明等项目文档
  update-notes/   # 更新说明、部署说明、上线说明、SQL 执行说明

update-packages/
  <release-id>/
    files-<release-id>.zip
    sql-<release-id>.zip
    manifest.json
    checksums.sha256
    sql-execution-plan.md   # 有 SQL 时必须存在
```

核心规则：

- 项目文档放到 `docs/specs/`
- 更新说明、部署说明放到 `docs/update-notes/`
- 更新包放到 `update-packages/<release-id>/`
- 默认生成增量更新包，而不是全量项目包
- zip 包内路径必须以当前项目目录作为根目录
- SQL 和普通文件必须分开打包
- 有 SQL 时必须提供执行顺序和回滚说明

## 安装方式

将本仓库中的 `project-update-packaging` 目录复制到你的 Codex skills 目录：

```bash
mkdir -p ~/.codex/skills
cp -R project-update-packaging ~/.codex/skills/
```

安装后目录示例：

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

## 使用方式

在 Codex 中可以直接要求：

```text
使用 project-update-packaging 帮我为这次修改生成更新说明和增量更新包。
```

或者显式指定：

```text
Use $project-update-packaging to prepare docs, update notes, SQL packages, and file update packages for this release.
```

## 脚本能力

### 1. 根据 Git diff 生成增量更新包

```bash
python3 ~/.codex/skills/project-update-packaging/scripts/build_update_package.py \
  --project-root . \
  --release-id 20260703-v1.2.3 \
  --base-ref <base-ref> \
  --head-ref WORKTREE
```

说明：

- `--project-root .` 表示当前目录是项目根目录
- `--release-id` 用作输出目录和 zip 文件名的一部分
- `--base-ref` 是对比基准
- `--head-ref WORKTREE` 表示包含当前工作区未提交变更和未跟踪文件

输出示例：

```text
update-packages/20260703-v1.2.3/
  files-20260703-v1.2.3.zip
  sql-20260703-v1.2.3.zip
  manifest.json
  checksums.sha256
  sql-execution-plan.md
```

### 2. 根据手写 manifest 生成更新包

```bash
python3 ~/.codex/skills/project-update-packaging/scripts/build_update_package.py \
  --project-root . \
  --release-id 20260703-v1.2.3 \
  --manifest manual-manifest.json \
  --sql-plan docs/update-notes/20260703-v1.2.3-sql-plan.md
```

`manual-manifest.json` 示例：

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

也支持 `.txt` 或 `.list` 文件，每行一个项目根相对路径；脚本会自动把 `.sql` 文件分到 SQL 包中。

### 3. 校验更新包

```bash
python3 ~/.codex/skills/project-update-packaging/scripts/validate_update_package.py \
  --project-root . \
  --release-dir update-packages/20260703-v1.2.3
```

校验内容包括：

- 更新包是否位于 `update-packages/<release-id>/`
- 文件包和 SQL 包是否分离
- zip 内路径是否为项目根相对路径
- zip 内是否错误包含项目目录名或绝对路径
- 是否误打包 `.git/`、`node_modules/`、`.env*`、`update-packages/` 等内容
- `docs/` 下文档是否只放在 `docs/specs/` 或 `docs/update-notes/`
- 有 SQL 时是否包含执行顺序和回滚说明
- `manifest.json` 是否与 zip 内容一致
- `checksums.sha256` 是否与实际文件一致

## SQL 执行计划要求

只要更新包中包含 SQL 文件，就必须提供 `sql-execution-plan.md`。

必须包含：

```markdown
## 执行顺序
1. db/migrations/001_add_user.sql

## 回滚说明
说明对应 rollback 脚本、备份恢复方式，或不可自动回滚时的人工处理步骤。
```

校验脚本会拒绝以下情况：

- 缺少 `sql-execution-plan.md`
- 缺少 `执行顺序`
- 缺少 `回滚说明` 或 `rollback`
- 文件中仍包含 `TODO`、`TBD`、`待补充`
- SQL 执行计划没有提到实际打包的 SQL 文件

## 默认排除项

默认不会打包：

- `.git/`
- `node_modules/`
- `vendor/`
- `.env`、`.env*`
- `update-packages/`
- `*.log`
- `logs/`
- `.cache/`
- `.pytest_cache/`
- `.mypy_cache/`
- `__pycache__/`
- `tmp/`、`temp/`、`.tmp/`
- `coverage/`

## 推荐 release-id 命名

```text
YYYYMMDD-<version-or-change-name>
```

示例：

```text
20260703-v1.2.3
20260703-inventory-fix
20260703-order-export
```

## 开源建议

如果你要把这个 skill 发布到 GitHub，推荐仓库结构：

```text
project-update-packaging/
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
```

推荐添加：

- `LICENSE`：建议使用 MIT License
- `.gitignore`：排除缓存、临时文件和测试生成物
- `README.zh-CN.md`：中文主页文档
- 示例 fixture：可选，用于展示打包前后的目录结构

## 适用场景

- AI 辅助开发后生成上线更新包
- 外包项目交付增量包
- 私有化部署项目补丁包
- 需要 SQL 和文件分开上线的系统
- 希望约束 Codex / AI 不乱放文档、不乱打包的团队规范

## 不适用场景

- 需要完整 CI/CD 发布系统的项目
- 需要构建 Docker 镜像、Helm Chart 或平台包管理的项目
- 需要数据库迁移工具强绑定的项目，例如 Flyway、Liquibase、Prisma migration 专用流程

这些场景可以在本 skill 的约定基础上继续扩展。

## 许可证

建议使用 MIT License 开源。
