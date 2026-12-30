"""Fixtures shared by the test folders."""

import json
import re
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from typer.testing import CliRunner, Result

from repotainer.cli import app
from repotainer.detection import BUILTIN_REGISTRY, BUILTIN_RULES, detect
from repotainer.detection.model import DetectionResult, Evidence, ToolEvidence
from repotainer.scanning.inventory import Inventory, scan_inventory
from repotainer.version_resolution import VersionResolution, resolve_tool


def pin(value: str, *directory: str) -> Evidence:
    return Evidence((*directory, ".python-version"), value=value, source=("python", "version-file"))


def requirement(value: str, *directory: str) -> Evidence:
    return Evidence(
        (*directory, "pyproject.toml"), ("project", "requires-python"), value, ("python", "requires-python")
    )


def resolve_builtin(evidence: ToolEvidence) -> VersionResolution:
    """Resolve evidence with the policy of the registered tool."""
    tool = BUILTIN_REGISTRY.get(evidence.tool)
    assert tool is not None and tool.installation is not None
    return resolve_tool(evidence, tool.installation)


class ProjectTestCase(unittest.TestCase):
    """Provide a temporary project for the scanner, the built-in rules, and the CLI."""

    def setUp(self) -> None:
        self.runner = CliRunner()
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def write(self, name: str, content: object = b"") -> Path:
        """Write bytes and text unchanged, and anything else as JSON."""
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if not isinstance(content, bytes):
            content = (content if isinstance(content, str) else json.dumps(content)).encode()
        path.write_bytes(content)
        return path

    def inventory(self) -> Inventory:
        result = scan_inventory(self.root, lambda root, threshold: False)
        assert result is not None
        return result

    def detect(self) -> DetectionResult:
        return detect(self.inventory(), BUILTIN_RULES)

    def evidence(self, tool: str) -> tuple[Evidence, ...]:
        return next((found.evidence for found in self.detect().tools if found.tool == tool), ())

    def generate(self, root: Path | None = None) -> tuple[Result, dict[str, str]]:
        """Run the CLI on a project and return the tool table it wrote."""
        root = root or self.root
        result = self.runner.invoke(app, [str(root)])
        self.assertEqual(result.exit_code, 0, result.output)
        return result, tomllib.loads((root / "mise.toml").read_text(encoding="utf-8"))["tools"]


class CliTestCase(ProjectTestCase):
    """Add dry runs, preview parsing, and a version conflict fixture."""

    def _project_tree(self, root: Path) -> dict[Path, tuple[str, bytes]]:
        return {
            path.relative_to(root): ("file", path.read_bytes()) if path.is_file() else ("directory", b"")
            for path in root.rglob("*")
        }

    def _invoke_dry_run(self, root: Path, *, answers: str = "", explicit_path: bool = True) -> Result:
        before = self._project_tree(root)
        args = ["--dry-run", str(root)] if explicit_path else ["--dry-run"]
        with patch("repotainer.commands.main.write_scaffold") as writer:
            result = self.runner.invoke(app, args, input=answers)
        writer.assert_not_called()
        self.assertEqual(self._project_tree(root), before)
        return result

    def _preview_files(self, result: Result) -> dict[Path, tuple[str, bytes]]:
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertTrue(result.stdout_bytes.endswith(b"Dry run complete. No files written.\n"), result.output)
        blocks = re.findall(
            rb"^(Would create|Would replace|Skipped|Approval unavailable) ([^\n]+)\n"
            rb"--- Begin proposed contents ---\n(.*?)\n--- End proposed contents ---\n",
            result.stdout_bytes,
            re.MULTILINE | re.DOTALL,
        )
        self.assertEqual(len(blocks), 4, result.output)
        proposals = {Path(path.decode()): (outcome.decode(), content) for outcome, path, content in blocks}
        self.assertEqual(len(proposals), 4, result.output)
        return proposals

    def _assert_generation_matches_preview(
        self, root: Path, proposals: dict[Path, tuple[str, bytes]], *, answers: str = ""
    ) -> Result:
        before = self._project_tree(root)
        result = self.runner.invoke(app, [str(root)], input=answers)
        self.assertEqual(result.exit_code, 0, result.output)
        after = self._project_tree(root)
        for path, (outcome, content) in proposals.items():
            if outcome in {"Would create", "Would replace"}:
                self.assertEqual(path in before, outcome == "Would replace", path)
                self.assertEqual(after.get(path), ("file", content), path)
            else:
                self.assertEqual(after.get(path), before.get(path), path)
        return result

    def write_manifest_conflict(self, root: Path) -> None:
        nested = root / "examples" / "legacy"
        nested.mkdir(parents=True)
        (root / "pyproject.toml").write_bytes(b'[project]\nrequires-python = ">=3.13,<3.14"\n')
        (nested / "pyproject.toml").write_bytes(b'[project]\nrequires-python = ">=3.12,<3.13"\n')
