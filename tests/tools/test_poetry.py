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


class PoetryProjectTests(ProjectTestCase):
    def test_poetry_alone_contributes_python_evidence_with_one_parse(self) -> None:
        self.write("pyproject.toml", b"[tool.poetry]\n")
        inventory = self.inventory()
        with patch("repotainer.detection.readers.tomllib.loads", wraps=tomllib.loads) as parse:
            result = detect(inventory, BUILTIN_RULES)

        parse.assert_called_once()
        observations = (Evidence(("pyproject.toml",), ("tool", "poetry")),)
        self.assertEqual(
            result, DetectionResult((ToolEvidence("poetry", observations), ToolEvidence("python", observations)), ())
        )

    def test_poetry_lockfile_contributes_python_evidence_without_being_opened(self) -> None:
        self.write("poetry.lock", b"\xff")
        inventory = self.inventory()
        with patch.object(Path, "open", side_effect=AssertionError("opened the Poetry lockfile")):
            result = detect(inventory, BUILTIN_RULES)

        observations = (Evidence(("poetry.lock",)),)
        self.assertEqual(
            result, DetectionResult((ToolEvidence("poetry", observations), ToolEvidence("python", observations)), ())
        )

    def test_poetry_evidence_adds_poetry_and_python_to_mise_config(self) -> None:
        fixtures = {
            "table": ({"pyproject.toml": "[tool.poetry]\n"}, "latest"),
            "lockfile": ({"poetry.lock": ""}, "latest"),
            "constraint": ({"pyproject.toml": '[tool.poetry.dependencies]\npython = ">=3.11,<3.13"\n'}, "3.11"),
            "standard-manifest": (
                {"pyproject.toml": '[project]\nrequires-python = ">=3.12,<3.13"\n', "poetry.lock": ""},
                "3.12",
            ),
        }
        for name, (files, python) in fixtures.items():
            with self.subTest(name=name):
                root = self.root / name
                root.mkdir()
                for filename, content in files.items():
                    (root / filename).write_text(content, encoding="utf-8")

                result = self.runner.invoke(app, [str(root)])

                self.assertEqual(result.exit_code, 0, result.output)
                self.assertIn("\npoetry\n", result.stdout)
                config = tomllib.loads((root / "mise.toml").read_text(encoding="utf-8"))
                self.assertEqual(config, {"tools": {"poetry": "latest", "python": python}})
