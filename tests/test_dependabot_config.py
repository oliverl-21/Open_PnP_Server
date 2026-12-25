"""Repository checks, run by `python -m unittest discover -s tests`."""

import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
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


def dependabot_problems(path: Path) -> list[str]:
    data = yaml.safe_load(path.read_text()) or {}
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


class DependabotConfigTest(unittest.TestCase):
    """943db3f added a `package-ecosyste` key, so Dependabot skipped the github-actions entry."""
    def test_every_update_entry_has_a_valid_package_ecosystem(self):
        self.assertEqual(dependabot_problems(ROOT / ".github" / "dependabot.yml"), [])
