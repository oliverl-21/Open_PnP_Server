"""Repository checks, run by `python -m unittest discover -s tests`."""

import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "scripts" / "check"
SETUP = ROOT / "scripts" / "setup-hooks"
PRE_COMMIT = ROOT / ".githooks" / "pre-commit"
PRE_PUSH = ROOT / ".githooks" / "pre-push"
WORKFLOW = ROOT / ".github" / "workflows" / "pylint.yml"


def git_mode(path: Path) -> str:
    listed = subprocess.check_output(
        ["git", "ls-files", "-s", str(path.relative_to(ROOT))],
        cwd=ROOT,
        text=True,
    )
    return listed.split()[0] if listed else ""


class LocalChecksTest(unittest.TestCase):
    """Guard the shared check script, hooks, and local setup."""

    def test_check_scripts_and_hooks_are_executable(self):
        for path in (CHECK, SETUP, PRE_COMMIT, PRE_PUSH):
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertTrue(path.is_file(), f"missing {path}")
                self.assertTrue(path.stat().st_mode & stat.S_IXUSR, f"{path} is not executable")
                self.assertEqual(git_mode(path), "100755")

    def test_ci_and_hooks_call_the_shared_check_script(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("scripts/check lint", workflow)
        self.assertIn("scripts/check test", workflow)
        self.assertNotIn("pylint --fail-under=10", workflow)
        self.assertNotIn("python -m unittest discover -s tests -v", workflow)
        self.assertIn('scripts/check" lint', PRE_COMMIT.read_text(encoding="utf-8"))
        self.assertIn('scripts/check" test', PRE_PUSH.read_text(encoding="utf-8"))

    def test_check_script_keeps_ci_pylint_threshold(self):
        source = CHECK.read_text(encoding="utf-8")
        self.assertIn("--fail-under=10", source)
        self.assertIn("git ls-files '*.py' ':!ansible/plugins/csv.py'", source)
        self.assertIn("unittest discover -s tests -v", source)

    def test_setup_hooks_sets_local_hooks_path_only(self):
        source = SETUP.read_text(encoding="utf-8")
        self.assertIn("git config --local core.hooksPath .githooks", source)
        self.assertNotIn("--global", source)
        self.assertNotIn("--system", source)

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            subprocess.check_call(["git", "init"], cwd=repo, stdout=subprocess.DEVNULL)
            scripts = repo / "scripts"
            scripts.mkdir()
            copied = scripts / "setup-hooks"
            copied.write_text(SETUP.read_text(encoding="utf-8"), encoding="utf-8")
            copied.chmod(copied.stat().st_mode | stat.S_IXUSR)
            before_global = subprocess.run(
                ["git", "config", "--global", "--get", "core.hooksPath"],
                cwd=repo,
                capture_output=True,
                text=True,
                check=False,
            )
            completed = subprocess.run(
                [str(copied)],
                cwd=repo,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            local = subprocess.check_output(
                ["git", "config", "--local", "--get", "core.hooksPath"],
                cwd=repo,
                text=True,
            ).strip()
            self.assertEqual(local, ".githooks")
            after_global = subprocess.run(
                ["git", "config", "--global", "--get", "core.hooksPath"],
                cwd=repo,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(before_global.returncode, after_global.returncode)
            self.assertEqual(before_global.stdout, after_global.stdout)

    def test_unknown_check_argument_fails(self):
        completed = subprocess.run(
            [str(CHECK), "nope"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 2, completed.stderr)
        self.assertIn("usage: scripts/check", completed.stderr)


if __name__ == "__main__":
    unittest.main()
