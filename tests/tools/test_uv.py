import tomllib
from pathlib import Path
from unittest.mock import patch

from repotainer.cli import app
from repotainer.detection import BUILTIN_RULES, detect
from repotainer.detection.model import (
    DetectionResult,
    Evidence,
    ToolEvidence,
)
from tests.support import ProjectTestCase


class UvProjectTests(ProjectTestCase):
    def test_uv_alone_contributes_python_evidence_without_opening_the_lockfile(self) -> None:
        self.write("uv.lock", b"\xff")
        inventory = self.inventory()
        with patch.object(Path, "open", side_effect=AssertionError("opened the uv lockfile")):
            result = detect(inventory, BUILTIN_RULES)

        observations = (Evidence(("uv.lock",)),)
        self.assertEqual(
            result, DetectionResult((ToolEvidence("python", observations), ToolEvidence("uv", observations)), ())
        )

    def test_nested_uv_evidence_populates_mise_config_at_scan_root(self) -> None:
        nested = self.root / "app"
        nested.mkdir()
        (nested / "uv.lock").touch()

        result = self.runner.invoke(app, [str(self.root)])

        self.assertEqual(result.exit_code, 0, result.output)
        config = tomllib.loads((self.root / "mise.toml").read_text(encoding="utf-8"))
        self.assertEqual(config, {"tools": {"python": "latest", "uv": "latest"}})
        self.assertFalse((nested / "mise.toml").exists())
