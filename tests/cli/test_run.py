import tomllib
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

from repotainer.cli import app
from repotainer.detection import BUILTIN_RULES, ToolRegistry, detect
from repotainer.detection.model import (
    DetectionResult,
    EntryReader,
    Evidence,
    InstallationPolicy,
    Selector,
    ToolDefinition,
    ToolEvidence,
    VersionOperations,
    VersionSource,
)
from repotainer.scaffold import ScaffoldWriteError
from repotainer.scanning.inventory import InventoryEntry, scan_inventory
from repotainer.scanning.repository import inspect_repository
from tests.support import CliTestCase


class RunTests(CliTestCase):
    def test_registry_only_tool_reaches_generated_mise(self) -> None:
        def extract(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
            content = reader.read_text(entry)
            return None if content is None else Evidence(entry.relative_path, value=content.strip())

        source_rule = VersionSource("pin", Selector(filename=".fixture-version"), extract, str)
        policy = InstallationPolicy(
            lambda request: request in {"latest", "fixture-7"},
            ((source_rule,),),
            VersionOperations(lambda values: values[0] if len(set(values)) == 1 else None, lambda value, _: value),
        )
        registry = ToolRegistry((ToolDefinition("fixture/tool", "Fixture Tool", installation=policy),))
        (self.root / ".fixture-version").write_text("fixture-7", encoding="utf-8")
        with patch("repotainer.commands.main.BUILTIN_REGISTRY", registry):
            result = self.runner.invoke(app, [str(self.root)])
        self.assertEqual(result.exit_code, 0, result.output)
        generated = tomllib.loads((self.root / "mise.toml").read_text(encoding="utf-8"))
        self.assertEqual(generated, {"tools": {"fixture/tool": "fixture-7"}})

    def test_default_directory_and_help(self) -> None:
        with chdir(self.root):
            root = self.root
            (root / "pyproject.toml").touch()
            inventory = scan_inventory(root, lambda *_: True)
            with patch("repotainer.commands.main.detect", wraps=detect) as detector:
                result = self.runner.invoke(app)
            detector.assert_called_once_with(inventory, BUILTIN_RULES)
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertIn(f"Scan root: {root}", result.stdout)
            self.assertIn("Files: 1", result.stdout)
            self.assertTrue((root / ".devcontainer" / "devcontainer.json").is_file())
            self.assertEqual((root / "mise.toml").read_bytes(), b"[tools]\n")
            help_result = self.runner.invoke(app, ["--help"])
            self.assertEqual(help_result.exit_code, 0, help_result.output)
            self.assertIn("Directory to inventory", help_result.stdout)
            self.assertIn("print detected tool evidence", help_result.stdout)
            self.assertIn("dev container scaffold", " ".join(help_result.stdout.split()))
            self.assertNotIn("--allow-no-git", help_result.stdout)

    def test_prints_complete_evidence_after_inventory(self) -> None:
        (self.root / ".python-version").write_text("3.13\n", encoding="utf-8")
        (self.root / "pyproject.toml").write_text(
            '[project]\nrequires-python = ">=3.12"\n[tool.poetry]\n', encoding="utf-8"
        )
        (self.root / "uv.lock").touch()

        result = self.runner.invoke(app, [str(self.root)])

        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Files: 3", result.stdout)
        config = tomllib.loads((self.root / "mise.toml").read_text(encoding="utf-8"))
        self.assertEqual(config, {"tools": {"poetry": "latest", "python": "3.13", "uv": "latest"}})
        self.assertIn(
            "Detected evidence\npoetry\n  pyproject.toml 'tool.poetry' (present)\n"
            "python\n  .python-version = '3.13'\n"
            "  pyproject.toml 'project.requires-python' = '>=3.12'\n"
            "  pyproject.toml 'tool.poetry' (present)\n  uv.lock (present)\n"
            "uv\n  uv.lock (present)\n",
            result.stdout,
        )
        self.assertLess(result.stdout.index("Files: 3"), result.stdout.index("Detected evidence"))

    def test_prints_declaration_diagnostics_alongside_evidence(self) -> None:
        (self.root / "pyproject.toml").write_text("[project\n", encoding="utf-8")
        (self.root / "uv.lock").touch()

        result = self.runner.invoke(app, [str(self.root)])

        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("  pyproject.toml (toml): invalid-toml\nCreated scaffold files:", result.stdout)
        self.assertTrue((self.root / ".devcontainer" / "devcontainer.json").is_file())
        self.assertIn('Recommended Mise request: python = "latest"', result.stderr)
        config = tomllib.loads((self.root / "mise.toml").read_text(encoding="utf-8"))
        self.assertEqual(config, {"tools": {"python": "latest", "uv": "latest"}})

    def test_version_warning_displays_control_characters_as_text(self) -> None:
        unusual = Evidence(("example\npath", ".python-version"), value="3.13.\x1b", source=("python", "version-file"))
        detection = DetectionResult((ToolEvidence("python", (unusual,)),), ())
        with patch("repotainer.commands.main.detect", return_value=detection):
            result = self.runner.invoke(app, [str(self.root)])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn(r"example\npath/.python-version", result.stdout)
        self.assertIn(r"example\npath/.python-version", result.stderr)
        self.assertIn(r"3.13.\x1b", result.stderr)
        self.assertNotIn("\x1b", result.stderr)
        self.assertEqual(tomllib.loads((self.root / "mise.toml").read_text()), {"tools": {"python": "latest"}})

    def test_detector_error_propagates_without_scan_error_or_success_output(self) -> None:
        error = ValueError("invalid built-in rule")
        with patch("repotainer.commands.main.detect", side_effect=error):
            result = self.runner.invoke(app, [str(self.root)])

        self.assertNotEqual(result.exit_code, 0)
        self.assertIs(result.exception, error)
        self.assertIn("No .git directory found", result.stdout)
        self.assertNotIn("Files:", result.stdout)
        self.assertNotIn("Detected evidence", result.stdout)
        self.assertEqual(result.stderr, "")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_subdirectory_is_its_own_scope(self) -> None:
        (self.root / ".git").mkdir()
        (self.root / ".gitignore").write_text("app/parent-only.txt\n", encoding="utf-8")
        target = self.root / "app"
        target.mkdir()
        (target / ".gitignore").write_text("local.txt\n", encoding="utf-8")
        (target / "parent-only.txt").touch()
        (target / "local.txt").touch()
        result = self.runner.invoke(app, [str(target)])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertTrue(result.stdout.startswith(f"Scan root: {target}\nGenerate · No .git directory found"))
        self.assertIn("Files: 2", result.stdout)

    def test_git_directory_is_informational_and_pruned(self) -> None:
        marker = self.root / ".git"
        marker.mkdir()
        (marker / "config").touch()
        result = self.runner.invoke(app, [str(self.root)])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertTrue(result.stdout.startswith(f"Scan root: {self.root}\nGenerate · Found a .git directory"))
        self.assertIn("Files: 0", result.stdout)
        self.assertIn("Pruned directories: 1", result.stdout)
        self.assertIn("No tool evidence found.\nCreated scaffold files:", result.stdout)

    def test_git_file_and_symlink_do_not_count_as_local_git(self) -> None:
        marker = self.root / ".git"
        marker.write_text("gitdir: elsewhere\n", encoding="utf-8")
        self.assertFalse(inspect_repository(self.root).has_git_directory)
        self.assertIn("Files: 0", self.runner.invoke(app, [str(self.root)]).stdout)
        marker.unlink()
        target = self.root / "metadata"
        target.mkdir()
        try:
            marker.symlink_to(target, target_is_directory=True)
        except OSError as error:
            self.skipTest(str(error))
        self.assertFalse(inspect_repository(self.root).has_git_directory)

    def test_invalid_targets_do_not_scan(self) -> None:
        file = self.root / "main.py"
        file.touch()
        git_contents = self.root / ".git" / "objects"
        git_contents.mkdir(parents=True)
        for path in (file, self.root / "missing", git_contents.parent, git_contents):
            with self.subTest(path=path), patch("repotainer.commands.main.detect") as detector:
                result = self.runner.invoke(app, [str(path)])
                detector.assert_not_called()
                self.assertEqual(result.exit_code, 2, result.output)
                self.assertIn(str(path), result.stderr)
                self.assertNotIn("Scan root:", result.stdout)
                self.assertNotIn("Detected evidence", result.stdout)
        self.assertFalse((self.root / ".devcontainer").exists())
        self.assertFalse((self.root / "mise.toml").exists())

    def test_explicit_symlink_is_rejected(self) -> None:
        link = self.root / "link"
        try:
            link.symlink_to(self.root, target_is_directory=True)
        except OSError as error:
            self.skipTest(str(error))
        result = self.runner.invoke(app, [str(link)])
        self.assertEqual(result.exit_code, 2, result.output)
        self.assertIn("link: expected a directory", result.stderr)

    def test_inventory_errors_identify_path_without_printing_summary(self) -> None:
        (self.root / ".gitignore").write_text("file[[:digit:]]\n", encoding="utf-8")
        with patch("repotainer.commands.main.detect") as detector:
            result = self.runner.invoke(app, [str(self.root)])
        detector.assert_not_called()
        self.assertEqual(result.exit_code, 2, result.output)
        self.assertIn(".gitignore:1:", result.stderr)
        self.assertNotIn("Files:", result.stdout)
        self.assertNotIn("Detected evidence", result.stdout)
        self.assertEqual(list(self.root.iterdir()), [self.root / ".gitignore"])

    def test_missing_git_is_distinct_from_metadata_errors(self) -> None:
        marker = self.root / ".git"
        lstat = Path.lstat

        def refuse_marker(path: Path):
            if path == marker:
                raise PermissionError(13, "Permission denied", str(path))
            return lstat(path)

        with patch.object(Path, "lstat", refuse_marker):
            result = self.runner.invoke(app, [str(self.root)])
        self.assertEqual(result.exit_code, 2, result.output)
        self.assertIn(str(marker), result.stderr)
        self.assertNotIn("Scan root:", result.stdout)

    def test_confirmation_outcomes(self) -> None:
        for index, (answer, status) in enumerate((("y\n", 0), ("n\n", 1), ("\n", 1), ("", 2))):
            with self.subTest(answer=answer), patch("repotainer.commands.main.detect", wraps=detect) as detector:
                target = self.root / str(index)
                target.mkdir()
                for file_index in range(1_002):
                    (target / str(file_index)).touch()
                inventory = scan_inventory(target, lambda *_: True)
                preview = self._invoke_dry_run(target, answers=answer)
                self.assertEqual(preview.exit_code, status, preview.output)
                self.assertEqual(preview.stderr.count("Continue?"), 1)
                if status == 0:
                    self.assertIn("Files: 1002", preview.stdout)
                    self._preview_files(preview)
                else:
                    self.assertNotIn("--- Begin proposed contents ---", preview.stdout)
                    self.assertIn("Inventory cancelled" if status == 1 else "input unavailable", preview.stderr)
                detector.reset_mock()
                result = self.runner.invoke(app, [str(target)], input=answer)
                self.assertEqual(result.exit_code, status, result.output)
                self.assertEqual(result.output.count("Continue?"), 1)
                if status == 0:
                    detector.assert_called_once_with(inventory, BUILTIN_RULES)
                    self.assertIn("Files: 1002", result.stdout)
                    self.assertTrue((target / ".devcontainer" / "devcontainer.json").is_file())
                else:
                    detector.assert_not_called()
                    self.assertNotIn("Files:", result.stdout)
                    self.assertNotIn("Detected evidence", result.stdout)
                    message = "Inventory cancelled" if status == 1 else "input unavailable"
                    self.assertIn(message, result.stderr)
                    self.assertFalse((target / ".devcontainer").exists())
                    self.assertFalse((target / "mise.toml").exists())

    def test_preserves_ignored_root_mise_and_reuses_existing_directory(self) -> None:
        (self.root / "uv.lock").touch()
        (self.root / ".gitignore").write_bytes(b"mise.toml\n")
        mise = self.root / "mise.toml"
        mise.write_bytes(b"[tools]\n")
        unrelated = self.root / ".devcontainer" / "notes.txt"
        unrelated.parent.mkdir()
        unrelated.write_bytes(b"keep me")
        result = self.runner.invoke(app, [str(self.root)])

        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Approval unavailable mise.toml", result.stdout)
        self.assertEqual(mise.read_bytes(), b"[tools]\n")
        self.assertEqual(unrelated.read_bytes(), b"keep me")
        self.assertTrue((unrelated.parent / "devcontainer.json").is_file())

    def test_reports_blocked_destinations_without_writing(self) -> None:
        (self.root / ".devcontainer").mkdir()
        (self.root / ".devcontainer" / "Dockerfile").mkdir()
        (self.root / ".devcontainer" / "devcontainer.json").mkdir()
        (self.root / "mise.toml").write_bytes(b"[tools]\n")

        result = self.runner.invoke(app, [str(self.root)])

        self.assertEqual(result.exit_code, 2, result.output)
        self.assertIn("Detected evidence", result.stdout)
        self.assertEqual(
            result.stderr.splitlines(),
            [
                "Error: Scaffold conflicts. No files created.",
                "  .devcontainer/Dockerfile",
                "  .devcontainer/devcontainer.json",
                "Preserved existing mise.toml.",
            ],
        )
        self.assertFalse((self.root / ".devcontainer" / "setup.sh").exists())
        self.assertEqual((self.root / "mise.toml").read_bytes(), b"[tools]\n")

    def test_devcontainer_conflict_reports_recommendations_before_stopping(self) -> None:
        (self.root / "uv.lock").touch()
        (self.root / ".devcontainer").write_bytes(b"blocked")

        preview = self._invoke_dry_run(self.root)
        self.assertEqual(preview.exit_code, 2, preview.output)
        self.assertIn("  .devcontainer", preview.stderr)
        self.assertNotIn("--- Begin proposed contents ---", preview.stdout)
        result = self.runner.invoke(app, [str(self.root)])

        self.assertEqual(result.exit_code, 2, result.output)
        self.assertIn("\nuv\n", result.stdout)
        self.assertIn('Recommended Mise request: uv = "latest"', result.stderr)
        self.assertIn("  .devcontainer", result.stderr)
        self.assertFalse((self.root / "mise.toml").exists())
        self.assertEqual((self.root / ".devcontainer").read_bytes(), b"blocked")

    def test_reports_generation_error_and_cleanup_details(self) -> None:
        error = ScaffoldWriteError(
            self.root / ".devcontainer" / "setup.sh",
            OSError("disk full"),
            ((self.root / ".devcontainer" / "Dockerfile", "permission denied"),),
        )
        with patch("repotainer.commands.main.write_scaffold", side_effect=error):
            result = self.runner.invoke(app, [str(self.root)])

        self.assertEqual(result.exit_code, 2, result.output)
        self.assertIn("Detected evidence", result.stdout)
        self.assertNotIn("Created scaffold files", result.stdout)
        self.assertIn("setup.sh: disk full", result.stderr)
        self.assertIn("Dockerfile: permission denied", result.stderr)
