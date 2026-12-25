"""Repository checks, run by `python -m unittest discover -s tests`."""

import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY_GLOB_CHARS = frozenset("*?[]")
# https://docs.github.com/code-security/dependabot/working-with-dependabot/dependabot-options-reference
ECOSYSTEMS = {
    "bazel", "bun", "bundler", "cargo", "composer", "conda", "devcontainers", "docker", "docker-compose",
    "dotnet-sdk", "elm", "github-actions", "gitsubmodule", "gomod", "gradle", "helm", "hex", "julia", "maven", "mix", "nix",
    "npm", "nuget", "pip", "pre-commit", "pub", "rust-toolchain", "sbt", "swift", "terraform", "uv", "vcpkg",
}
UPDATE_KEYS = {
    "package-ecosystem", "directory", "directories", "schedule", "groups", "open-pull-requests-limit", "labels",
    "ignore", "allow", "target-branch", "rebase-strategy", "commit-message", "reviewers", "assignees", "milestone",
    "pull-request-branch-name", "vendor", "versioning-strategy", "cooldown", "insecure-external-code-execution",
    "registries", "multi-ecosystem-group", "patterns", "exclude-patterns", "name", "applies-to",
}


def load_dependabot(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def dependabot_problems(path: Path) -> list[str]:
    data = load_dependabot(path)
    problems = []
    for index, entry in enumerate(data.get("updates") or []):
        if not isinstance(entry, dict):
            problems.append(f"{path.name}: updates[{index}] is not a mapping")
            continue
        unknown = sorted(set(entry) - UPDATE_KEYS)
        if unknown:
            problems.append(f"{path.name}: updates[{index}] has unknown key(s) {unknown}")
        if entry.get("package-ecosystem") not in ECOSYSTEMS:
            problems.append(
                f"{path.name}: updates[{index}] needs a valid package-ecosystem, got {entry.get('package-ecosystem')!r}"
            )
    return problems


def update_directories(entry: dict) -> list[tuple[str, str]]:
    found = []
    if "directory" in entry:
        found.append(("directory", entry["directory"]))
    directories = entry.get("directories")
    if isinstance(directories, list):
        found.extend(("directories", item) for item in directories)
    return found


def resolve_dependabot_directory(directory: str) -> Path:
    relative = directory.strip()
    if relative in ("", "/", "."):
        return ROOT
    return (ROOT / relative.lstrip("/")).resolve()


class DependabotConfigTest(unittest.TestCase):
    """943db3f added a `package-ecosyste` key, so Dependabot skipped the github-actions entry."""

    def setUp(self):
        self.path = ROOT / ".github" / "dependabot.yml"
        self.updates = load_dependabot(self.path).get("updates") or []

    def test_every_update_entry_has_a_valid_package_ecosystem(self):
        self.assertEqual(dependabot_problems(self.path), [])

    def test_directory_has_no_glob_and_exists(self):
        self.assertTrue(self.updates)
        for index, entry in enumerate(self.updates):
            with self.subTest(index=index):
                self.assertIsInstance(entry, dict)
                directories = update_directories(entry)
                self.assertTrue(directories, f"updates[{index}] needs directory or directories")
                for key, value in directories:
                    self.assertIsInstance(value, str)
                    if key == "directory":
                        self.assertFalse(
                            DIRECTORY_GLOB_CHARS.intersection(value),
                            f"updates[{index}] directory must not include a glob pattern, got {value!r}",
                        )
                    if key == "directories" and DIRECTORY_GLOB_CHARS.intersection(value):
                        continue
                    resolved = resolve_dependabot_directory(value)
                    self.assertTrue(
                        resolved.is_dir(),
                        f"updates[{index}] {key} {value!r} does not exist in the repo",
                    )
