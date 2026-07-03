import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = ROOT / "project-update-packaging"
BUILD = SKILL_DIR / "scripts" / "build_update_package.py"
VALIDATE = SKILL_DIR / "scripts" / "validate_update_package.py"


def run(cmd, cwd, expect=0):
    result = subprocess.run(cmd, cwd=cwd, text=True, capture_output=True)
    if result.returncode != expect:
        raise AssertionError(
            f"command failed: {' '.join(map(str, cmd))}\n"
            f"returncode={result.returncode}\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
        )
    return result


def git(cwd, *args):
    return run(["git", *args], cwd=cwd)


class ProjectUpdatePackagingTests(unittest.TestCase):
    def make_repo(self, tmp_root: Path) -> Path:
        repo = tmp_root / "fixture-app"
        repo.mkdir()
        git(repo, "init")
        git(repo, "config", "user.email", "codex@example.test")
        git(repo, "config", "user.name", "Codex Test")
        (repo / "src").mkdir()
        (repo / "src" / "app.py").write_text("print('v1')\n", encoding="utf-8")
        (repo / "docs" / "specs").mkdir(parents=True)
        (repo / "docs" / "specs" / "initial.md").write_text("# Initial spec\n", encoding="utf-8")
        git(repo, "add", ".")
        git(repo, "commit", "-m", "initial")
        return repo

    def test_git_diff_builds_incremental_packages_with_project_root_relative_paths(self):
        with tempfile.TemporaryDirectory() as td:
            repo = self.make_repo(Path(td))
            base = run(["git", "rev-parse", "HEAD"], cwd=repo).stdout.strip()

            (repo / "src" / "app.py").write_text("print('v2')\n", encoding="utf-8")
            (repo / "db").mkdir()
            (repo / "db" / "001_add_user.sql").write_text("create table users(id int);\n", encoding="utf-8")
            (repo / "docs" / "update-notes").mkdir(parents=True)
            (repo / "docs" / "update-notes" / "20260703-v2-update.md").write_text("# v2 update\n", encoding="utf-8")
            (repo / "node_modules").mkdir()
            (repo / "node_modules" / "ignored.js").write_text("ignored\n", encoding="utf-8")
            (repo / ".env.local").write_text("SECRET=1\n", encoding="utf-8")
            (repo / "update-packages").mkdir()
            (repo / "update-packages" / "old.zip").write_text("ignored\n", encoding="utf-8")

            run([
                sys.executable, str(BUILD),
                "--project-root", str(repo),
                "--release-id", "20260703-v2",
                "--base-ref", base,
                "--head-ref", "WORKTREE",
            ], cwd=repo)

            release = repo / "update-packages" / "20260703-v2"
            self.assertTrue((release / "files-20260703-v2.zip").exists())
            self.assertTrue((release / "sql-20260703-v2.zip").exists())
            with zipfile.ZipFile(release / "files-20260703-v2.zip") as zf:
                names = set(zf.namelist())
            self.assertIn("src/app.py", names)
            self.assertIn("docs/update-notes/20260703-v2-update.md", names)
            self.assertTrue(all(not name.startswith("fixture-app/") for name in names))
            self.assertTrue(all(not name.startswith("/") for name in names))
            self.assertNotIn("db/001_add_user.sql", names)
            self.assertTrue(all("node_modules" not in name for name in names))
            self.assertTrue(all(not name.startswith("update-packages/") for name in names))
            self.assertTrue(all(not Path(name).name.startswith(".env") for name in names))

            with zipfile.ZipFile(release / "sql-20260703-v2.zip") as zf:
                self.assertEqual(zf.namelist(), ["db/001_add_user.sql"])

            manifest = json.loads((release / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual([entry["path"] for entry in manifest["files"]], [
                "docs/update-notes/20260703-v2-update.md",
                "src/app.py",
            ])
            self.assertEqual([entry["path"] for entry in manifest["sql"]], ["db/001_add_user.sql"])

    def test_manual_manifest_builds_packages_and_validate_passes_with_completed_sql_plan(self):
        with tempfile.TemporaryDirectory() as td:
            repo = self.make_repo(Path(td))
            (repo / "src" / "app.py").write_text("print('manual')\n", encoding="utf-8")
            (repo / "db").mkdir(exist_ok=True)
            (repo / "db" / "002_manual.sql").write_text("alter table users add column name text;\n", encoding="utf-8")
            (repo / "docs" / "update-notes").mkdir(parents=True, exist_ok=True)
            note = repo / "docs" / "update-notes" / "20260703-manual-update.md"
            note.write_text("# manual update\n", encoding="utf-8")
            manifest = repo / "manual-manifest.json"
            manifest.write_text(json.dumps({"files": ["src/app.py", str(note.relative_to(repo))], "sql": ["db/002_manual.sql"]}), encoding="utf-8")
            sql_plan = repo / "sql-plan.md"
            sql_plan.write_text("# SQL 执行计划\n\n## 执行顺序\n1. db/002_manual.sql\n\n## 回滚说明\n执行对应 rollback 脚本或备份恢复。\n", encoding="utf-8")

            run([
                sys.executable, str(BUILD),
                "--project-root", str(repo),
                "--release-id", "20260703-manual",
                "--manifest", str(manifest),
                "--sql-plan", str(sql_plan),
            ], cwd=repo)
            release = repo / "update-packages" / "20260703-manual"
            run([sys.executable, str(VALIDATE), "--project-root", str(repo), "--release-dir", str(release)], cwd=repo)

    def test_validate_fails_when_sql_execution_order_or_rollback_is_missing(self):
        with tempfile.TemporaryDirectory() as td:
            repo = self.make_repo(Path(td))
            (repo / "db").mkdir(exist_ok=True)
            (repo / "db" / "003_missing_plan.sql").write_text("select 1;\n", encoding="utf-8")
            (repo / "docs" / "update-notes").mkdir(parents=True, exist_ok=True)
            (repo / "docs" / "update-notes" / "20260703-bad-update.md").write_text("# bad\n", encoding="utf-8")
            manifest = repo / "manual-manifest.json"
            manifest.write_text(json.dumps({"files": ["docs/update-notes/20260703-bad-update.md"], "sql": ["db/003_missing_plan.sql"]}), encoding="utf-8")
            run([
                sys.executable, str(BUILD),
                "--project-root", str(repo),
                "--release-id", "20260703-bad",
                "--manifest", str(manifest),
            ], cwd=repo)
            release = repo / "update-packages" / "20260703-bad"
            result = subprocess.run([sys.executable, str(VALIDATE), "--project-root", str(repo), "--release-dir", str(release)], cwd=repo, text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertTrue("SQL" in result.stderr or "sql" in result.stderr)
            self.assertTrue("执行顺序" in result.stderr or "rollback" in result.stderr.lower() or "回滚" in result.stderr)

    def test_validate_rejects_wrong_docs_location_and_wrong_zip_root(self):
        with tempfile.TemporaryDirectory() as td:
            repo = self.make_repo(Path(td))
            release = repo / "update-packages" / "20260703-invalid"
            release.mkdir(parents=True)
            with zipfile.ZipFile(release / "files-20260703-invalid.zip", "w") as zf:
                zf.writestr("fixture-app/src/app.py", "bad root")
                zf.writestr("docs/random.md", "wrong docs dir")
            with zipfile.ZipFile(release / "sql-20260703-invalid.zip", "w"):
                pass
            manifest = {
                "release_id": "20260703-invalid",
                "packages": {"files": "files-20260703-invalid.zip", "sql": "sql-20260703-invalid.zip"},
                "files": [{"path": "fixture-app/src/app.py"}, {"path": "docs/random.md"}],
                "sql": [],
            }
            (release / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            lines = []
            for name in ["files-20260703-invalid.zip", "sql-20260703-invalid.zip"]:
                digest = hashlib.sha256((release / name).read_bytes()).hexdigest()
                lines.append(f"{digest}  {name}\n")
            (release / "checksums.sha256").write_text("".join(lines), encoding="utf-8")

            result = subprocess.run([sys.executable, str(VALIDATE), "--project-root", str(repo), "--release-dir", str(release)], cwd=repo, text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertTrue("docs/specs" in result.stderr or "docs/update-notes" in result.stderr)
            self.assertTrue("root" in result.stderr.lower() or "项目根" in result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
