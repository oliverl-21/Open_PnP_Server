import os
import re
import stat
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
REQUIREMENTS = REPO / "requirements.txt"
PNP_VERIFY = REPO / ".cursor" / "skills" / "verify-open-pnp" / "scripts" / "pnp-verify"
PIN_RE = re.compile(r"^([A-Za-z0-9_.-]+)==([^\s]+)$")
UNUSED = ("certifi", "chardet", "idna", "urllib3")
HELPER_PACKAGES = ("Flask", "xmltodict")


def requirement_lines():
    lines = []
    for raw in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#"):
            lines.append(line)
    return lines


def pinned_requirements():
    pins = {}
    for line in requirement_lines():
        match = PIN_RE.match(line)
        if match:
            pins[match.group(1).lower()] = match.group(2)
    return pins


class PackagingTests(unittest.TestCase):
    """Guard the helper mode and the pinned requirement list."""

    def test_pnp_verify_is_executable(self):
        mode = PNP_VERIFY.stat().st_mode
        self.assertTrue(mode & stat.S_IXUSR, f"{PNP_VERIFY} is not executable")
        listed = subprocess.check_output(
            ["git", "ls-files", "-s", str(PNP_VERIFY.relative_to(REPO))],
            cwd=REPO,
            text=True,
        )
        self.assertTrue(listed.startswith("100755 "), listed)
        env = os.environ.copy()
        env["PATH"] = str(PNP_VERIFY.parent) + os.pathsep + env.get("PATH", "")
        completed = subprocess.run(
            ["pnp-verify", "--help"],
            cwd=REPO,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("pnp-verify", completed.stdout)

    def test_pnp_verify_pins_match_requirements(self):
        pins = pinned_requirements()
        source = PNP_VERIFY.read_text(encoding="utf-8")
        for name in HELPER_PACKAGES:
            version = pins.get(name.lower())
            self.assertIsNotNone(version, f"{name} is not pinned in requirements.txt")
            hardcoded = re.findall(rf"{re.escape(name)}==([^\s\"']+)", source, flags=re.IGNORECASE)
            if hardcoded:
                for found in hardcoded:
                    self.assertEqual(found, version, f"{name} pin drifted: helper {found} requirements {version}")
            else:
                self.assertIn("requirements.txt", source)

    def test_requirements_lines_are_pinned(self):
        lines = requirement_lines()
        self.assertTrue(lines)
        names = []
        for line in lines:
            match = PIN_RE.match(line)
            self.assertIsNotNone(match, f"unpinned requirement: {line}")
            names.append(match.group(1).lower())
        self.assertIn("flask", names)
        self.assertIn("xmltodict", names)
        self.assertIn("ansible", names)

    def test_requirements_omit_unused_packages(self):
        names = [line.split("==", 1)[0].strip().lower() for line in requirement_lines()]
        for unused in UNUSED:
            self.assertNotIn(unused, names)


if __name__ == "__main__":
    unittest.main()
