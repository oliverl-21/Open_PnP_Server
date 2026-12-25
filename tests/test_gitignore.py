"""Repository checks, run by `python -m unittest discover -s tests`."""

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class GitignoreTest(unittest.TestCase):
    """11312b4 added `.github` to .gitignore, so new workflow files were invisible to git status."""

    def test_ci_config_is_not_ignored(self):
        for rel in (".github/dependabot.yml", ".github/workflows/pylint.yml"):
            with self.subTest(path=rel):
                ignored = subprocess.run(
                    ["git", "check-ignore", "-q", "--no-index", rel], cwd=ROOT, check=False
                ).returncode == 0
                self.assertFalse(ignored, f".gitignore hides {rel}. Remove the matching rule.")
