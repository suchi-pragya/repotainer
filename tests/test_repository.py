import re
import tempfile
import tomllib
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

from typer.testing import CliRunner, Result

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


class RepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runner = CliRunner()
        temporary_directory = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temporary_directory).resolve()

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

    def test_registered_menu_shows_evidence_derived_latest_once_and_last(self) -> None:
        def extract(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
            content = reader.read_text(entry)
            return None if content is None else Evidence(entry.relative_path, value=content.strip())

        source_rule = VersionSource("pin", Selector(filename=".fixture-version"), extract, str)
        policy = InstallationPolicy(
            lambda request: request in {"latest", "fixed"},
            ((source_rule,),),
            VersionOperations(lambda values: values[0] if len(set(values)) == 1 else None, lambda value, _: value),
        )
        registry = ToolRegistry((ToolDefinition("fixture", "Fixture Tool", installation=policy),))
        (self.root / ".fixture-version").write_text("latest", encoding="utf-8")
        (self.root / "nested").mkdir()
        (self.root / "nested" / ".fixture-version").write_text("fixed", encoding="utf-8")
        with (
            patch("repotainer.commands.main.BUILTIN_REGISTRY", registry),
            patch("repotainer.commands.main._can_prompt", return_value=True),
        ):
            result = self.runner.invoke(app, [str(self.root)], input="2\n")
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Choose a Fixture Tool version", result.stderr)
        self.assertIn("1. fixed\n     nested/.fixture-version", result.stderr)
        self.assertIn("2. latest\n     .fixture-version = 'latest'", result.stderr)
        self.assertNotIn("3. latest", result.stderr)
        self.assertEqual(tomllib.loads((self.root / "mise.toml").read_text()), {"tools": {"fixture": "latest"}})

    def test_existing_mise_preview_uses_registered_formats_and_withholds_unknown_values(self) -> None:
        (self.root / "mise.toml").write_text(
            '[tools]\npython = "3.15.0rc1"\nuv = "3.12"\nunknown_latest = "latest"\nunknown_number = "3.12"\n',
            encoding="utf-8",
        )
        result = self._invoke_dry_run(self.root)
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Current Mise request: 'python' = \"3.15.0rc1\"", result.stderr)
        for tool in ("uv", "unknown_latest", "unknown_number"):
            self.assertIn(f"Current Mise request: {tool!r} = custom request", result.stderr)

    def test_existing_mise_preview_ignores_a_leading_byte_order_mark(self) -> None:
        content = b'\xef\xbb\xbf[tools]\npython = "3.12"\n'
        (self.root / "mise.toml").write_bytes(content)
        result = self._invoke_dry_run(self.root)
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Current Mise request: 'python' = \"3.12\"", result.stderr)
        self.assertEqual((self.root / "mise.toml").read_bytes(), content)

    def test_dry_run_previews_fresh_project_for_explicit_and_default_path(self) -> None:
        (self.root / ".python-version").write_bytes(b"3.13.7\n")
        (self.root / "pyproject.toml").write_bytes(b'[project]\nrequires-python = ">=3.13,<3.14"\n')
        (self.root / "uv.lock").touch()

        result = self._invoke_dry_run(self.root)
        proposals = self._preview_files(result)
        self.assertEqual(
            [path.as_posix() for path in proposals],
            [".devcontainer/Dockerfile", ".devcontainer/setup.sh", "mise.toml", ".devcontainer/devcontainer.json"],
        )
        self.assertTrue(all(outcome == "Would create" for outcome, _ in proposals.values()))
        self.assertEqual(proposals[Path("mise.toml")][1], b'[tools]\npython = "3.13.7"\nuv = "latest"\n')
        self.assertIn(f"Scan root: {self.root}", result.stdout)
        self.assertIn("Detected evidence", result.stdout)
        self.assertIn('Recommended Mise request: python = "3.13.7"', result.stderr)
        with chdir(self.root):
            default = self._invoke_dry_run(self.root, explicit_path=False)
        self.assertEqual(default.stdout_bytes, result.stdout_bytes)
        self.assertIn("--dry-run", self.runner.invoke(app, ["--help"]).stdout)
        self._assert_generation_matches_preview(self.root, proposals)

    def test_dry_run_preserves_payload_whitespace_and_newlines(self) -> None:
        templates = self.root / "resources" / "scaffold_templates"
        templates.mkdir(parents=True)
        (templates / "Dockerfile").write_bytes(b"FROM scratch\r\n\r\n  # indented\n")
        (templates / "setup.sh").write_bytes(b"#!/bin/bash\n\necho setup  ")
        (templates / "devcontainer.json").write_bytes(b"{}\n")
        project = self.root / "project"
        project.mkdir()

        with patch("repotainer.scaffold.files", return_value=templates.parent):
            proposals = self._preview_files(self._invoke_dry_run(project))
            self._assert_generation_matches_preview(project, proposals)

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

    def test_nested_uv_evidence_populates_mise_config_at_scan_root(self) -> None:
        nested = self.root / "app"
        nested.mkdir()
        (nested / "uv.lock").touch()

        result = self.runner.invoke(app, [str(self.root)])

        self.assertEqual(result.exit_code, 0, result.output)
        config = tomllib.loads((self.root / "mise.toml").read_text(encoding="utf-8"))
        self.assertEqual(config, {"tools": {"python": "latest", "uv": "latest"}})
        self.assertFalse((nested / "mise.toml").exists())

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

    def test_manifest_takes_precedence_over_conflicting_series(self) -> None:
        (self.root / ".python-version").write_text("3.12\n", encoding="utf-8")
        (self.root / "pyproject.toml").write_text('[project]\nrequires-python = ">=3.13"\n', encoding="utf-8")

        result = self.runner.invoke(app, [str(self.root)])

        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("= '3.12'", result.stdout)
        self.assertIn("= '>=3.13'", result.stdout)
        config = tomllib.loads((self.root / "mise.toml").read_text(encoding="utf-8"))
        self.assertEqual(config, {"tools": {"python": "3.13"}})
        self.assertIn("using the highest-priority evidence", result.stderr)
        self.assertIn("Set aside: .python-version", result.stderr)

    def test_nested_manifest_takes_precedence_over_root_exact_pin(self) -> None:
        for selected in (".", "examples/legacy"):
            with self.subTest(selected=selected), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary).resolve()
                nested = root / "examples" / "legacy"
                nested.mkdir(parents=True)
                (root / ".python-version").write_bytes(b"3.13.2\n")
                (nested / "pyproject.toml").write_bytes(b'[project]\nrequires-python = ">=3.12,<3.13"\n')
                target = root / selected

                result = self.runner.invoke(app, [str(target)])

                self.assertEqual(result.exit_code, 0, result.output)
                self.assertNotIn("Choose a Python version", result.output)
                self.assertEqual(tomllib.loads((target / "mise.toml").read_text()), {"tools": {"python": "3.12"}})
                self.assertTrue((target / ".devcontainer" / "devcontainer.json").is_file())
                if selected == ".":
                    self.assertIn("examples/legacy/pyproject.toml", result.stderr)
                    self.assertIn("Set aside: .python-version = '3.13.2'", result.stderr)
                else:
                    self.assertNotIn(".python-version", result.output)
                    self.assertFalse((root / "mise.toml").exists())

    def test_invalid_manifest_warns_and_keeps_supported_pin(self) -> None:
        (self.root / ".python-version").write_text("3.13.7", encoding="utf-8")
        (self.root / "pyproject.toml").write_text('[project]\nrequires-python = "banana"\n', encoding="utf-8")
        result = self.runner.invoke(app, [str(self.root)])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("pyproject.toml 'project.requires-python' = 'banana'", result.stderr)
        self.assertIn("invalid version declaration", result.stderr)
        self.assertEqual(tomllib.loads((self.root / "mise.toml").read_text()), {"tools": {"python": "3.13.7"}})

    def test_exact_prerelease_reaches_dry_run_and_generated_mise(self) -> None:
        (self.root / "pyproject.toml").write_bytes(b'[project]\nrequires-python = "==3.15.0rc1"\n')
        proposals = self._preview_files(self._invoke_dry_run(self.root))
        preview = proposals[Path("mise.toml")][1].decode()
        self.assertEqual(tomllib.loads(preview), {"tools": {"python": "3.15.0rc1"}})
        self._assert_generation_matches_preview(self.root, proposals)

    def write_manifest_conflict(self, root: Path) -> None:
        nested = root / "examples" / "legacy"
        nested.mkdir(parents=True)
        (root / "pyproject.toml").write_bytes(b'[project]\nrequires-python = ">=3.13,<3.14"\n')
        (nested / "pyproject.toml").write_bytes(b'[project]\nrequires-python = ">=3.12,<3.13"\n')

    def test_interactive_version_choices_include_latest_and_retry_invalid_input(self) -> None:
        for choice, request in enumerate(("3.12", "3.13", "latest"), 1):
            with self.subTest(choice=choice), patch("repotainer.commands.main._can_prompt", return_value=True):
                root = self.root / str(choice)
                self.write_manifest_conflict(root)
                result = self.runner.invoke(app, [str(root)], input=f"9\n{choice}\n")
                self.assertEqual(result.exit_code, 0, result.output)
                self.assertEqual(tomllib.loads((root / "mise.toml").read_text()), {"tools": {"python": request}})
                menu = [
                    line.strip() for line in result.stderr.splitlines() if line.startswith(("  1.", "  2.", "  3."))
                ]
                self.assertEqual(
                    menu,
                    [
                        "1. 3.12",
                        "2. 3.13",
                        "3. latest",
                    ]
                    * 2,
                )
                self.assertIn("Choose a number from 1 to 3.", result.stderr)
                self.assertNotIn("Choose a Python version", result.stdout)

    def test_prompt_uses_stdin_and_stderr_terminals(self) -> None:
        for stdin_tty, stderr_tty in ((True, True), (False, True), (True, False)):
            with (
                self.subTest(stdin=stdin_tty, stderr=stderr_tty),
                patch("repotainer.commands.main._can_prompt", return_value=stdin_tty and stderr_tty),
            ):
                root = self.root / f"{stdin_tty}-{stderr_tty}"
                self.write_manifest_conflict(root)
                interactive = stdin_tty and stderr_tty
                result = self.runner.invoke(app, [str(root)], input="2\n" if interactive else "")
                self.assertEqual(result.exit_code, 0 if interactive else 2, result.output)
                self.assertEqual("Choose a Python version" in result.stderr, interactive)
                if interactive:
                    self.assertEqual(tomllib.loads((root / "mise.toml").read_text()), {"tools": {"python": "3.13"}})
                else:
                    self.assertIn("Candidate: 3.12", result.stderr)
                    self.assertIn("examples/legacy/pyproject.toml", result.stderr)
                    self.assertFalse((root / "mise.toml").exists())

    def test_unattended_conflict_preempts_blocked_destination_in_dry_run_and_write(self) -> None:
        self.write_manifest_conflict(self.root)
        (self.root / ".devcontainer").touch()
        before = self._project_tree(self.root)
        for args in (["--dry-run"], []):
            with self.subTest(args=args), patch("repotainer.commands.main.inspect_scaffold") as inspect:
                result = self.runner.invoke(app, [*args, str(self.root)])
                inspect.assert_not_called()
                self.assertEqual(result.exit_code, 2, result.output)
                self.assertIn(
                    "Candidate: 3.12\n    examples/legacy/pyproject.toml 'project.requires-python'", result.stderr
                )
                self.assertIn("Candidate: 3.13\n    pyproject.toml 'project.requires-python'", result.stderr)
                self.assertNotIn("--- Begin proposed contents ---", result.stdout)
                self.assertEqual(self._project_tree(self.root), before)

    def test_conflict_with_one_usable_candidate_still_prompts(self) -> None:
        self.write_manifest_conflict(self.root)
        (self.root / "pyproject.toml").write_text('[project]\nrequires-python = ">=3.13,<3.13"\n', encoding="utf-8")
        with patch("repotainer.commands.main._can_prompt", return_value=True):
            result = self.runner.invoke(app, [str(self.root)], input="1\n")
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("1. 3.12", result.stderr)
        self.assertIn("2. latest", result.stderr)

    def test_interrupted_version_prompt_leaves_project_untouched(self) -> None:
        self.write_manifest_conflict(self.root)
        for interruption in (EOFError, KeyboardInterrupt):
            with (
                self.subTest(interruption=interruption),
                patch("repotainer.commands.main._can_prompt", return_value=True),
                patch("repotainer.terminal.Terminal._readline", side_effect=interruption),
                patch("repotainer.commands.main.write_scaffold") as writer,
            ):
                preview = self._invoke_dry_run(self.root)
                self.assertEqual(preview.exit_code, 2, preview.output)
                self.assertIn("Scaffold selection cancelled", preview.stderr)
                self.assertNotIn("--- Begin proposed contents ---", preview.stdout)
                result = self.runner.invoke(app, [str(self.root)])
                self.assertEqual(result.exit_code, 2, result.output)
                self.assertIn("Scaffold selection cancelled", result.stderr)
                writer.assert_not_called()
        self.assertFalse((self.root / "mise.toml").exists())
        self.assertFalse((self.root / ".devcontainer").exists())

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

    def test_quit_cancels_version_and_replacement_decisions(self) -> None:
        self.write_manifest_conflict(self.root)
        config = self.root / ".devcontainer" / "devcontainer.json"
        config.parent.mkdir()
        config.write_bytes(b"{}\n")
        (self.root / "mise.toml").write_bytes(b'[tools]\npython = "3.11"\n')
        before = self._project_tree(self.root)

        for answers in ("q\n", "1\np\nQ\n", "1\ny\np\nq\n"):
            with (
                self.subTest(answers=answers),
                patch("repotainer.commands.main._can_prompt", return_value=True),
                patch("repotainer.commands.main.write_scaffold") as writer,
            ):
                result = self.runner.invoke(app, [str(self.root)], input=answers)
                writer.assert_not_called()
                self.assertEqual(result.exit_code, 2, result.output)
                self.assertIn("Wizard cancelled. No files written.", result.stderr)
                self.assertEqual(self._project_tree(self.root), before)

    def test_preview_repeats_without_recording_approval(self) -> None:
        config = self.root / ".devcontainer" / "devcontainer.json"
        config.parent.mkdir()
        config.write_bytes(b"{}\n")
        (self.root / "mise.toml").write_bytes(b'[tools]\npython = "3.12"\n')
        (self.root / ".python-version").write_bytes(b"3.13\n")

        with patch("repotainer.commands.main._can_prompt", return_value=True):
            result = self._invoke_dry_run(self.root, answers=" Preview \np\n\np\n YES \n")

        proposals = self._preview_files(result)
        approvals = re.findall(r"(?m)^(?:Approved|Skipped) · .+$", result.stderr)
        self.assertEqual(approvals, ["Skipped · Dev Container scaffold", "Approved · Mise configuration"])
        self.assertEqual(result.stderr.count("Replace existing Dev Container"), 3)
        self.assertEqual(result.stderr.count("Replace existing Mise"), 2)
        for path, (outcome, content) in proposals.items():
            self.assertEqual(outcome, "Would replace" if path == Path("mise.toml") else "Skipped")
            self.assertIn(content.decode(), result.stderr)
        self.assertEqual(result.stderr.count("--- Begin proposed contents ---"), 7)

    def test_replacement_groups_are_approved_independently_after_preview(self) -> None:
        for devcontainer, mise in (("y", "y"), ("n", "y"), ("y", "n"), ("n", "n")):
            with (
                self.subTest(devcontainer=devcontainer, mise=mise),
                patch("repotainer.commands.main._can_prompt", return_value=True),
            ):
                root = self.root / f"{devcontainer}-{mise}"
                config = root / ".devcontainer" / "devcontainer.json"
                config.parent.mkdir(parents=True)
                config.write_bytes(b'{"name": "existing"}\n')
                (root / ".python-version").write_bytes(b"3.13.7\n")
                (root / "mise.toml").write_bytes(b'[tools]\npython = "3.12"\n')

                answers = f"{devcontainer}\n{mise}\n"
                preview = self._invoke_dry_run(root, answers=answers)
                proposals = self._preview_files(preview)
                self.assertLess(
                    preview.output.index("Replace existing Dev Container"),
                    preview.output.index("Replace existing Mise"),
                )
                self.assertLess(
                    preview.output.index("Replace existing Mise"), preview.output.index("--- Begin proposed")
                )
                self.assertEqual(
                    {path.as_posix(): outcome for path, (outcome, _) in proposals.items()},
                    {
                        ".devcontainer/Dockerfile": "Would create" if devcontainer == "y" else "Skipped",
                        ".devcontainer/setup.sh": "Would create" if devcontainer == "y" else "Skipped",
                        ".devcontainer/devcontainer.json": "Would replace" if devcontainer == "y" else "Skipped",
                        "mise.toml": "Would replace" if mise == "y" else "Skipped",
                    },
                )
                self.assertEqual(proposals[Path("mise.toml")][1], b'[tools]\npython = "3.13.7"\n')
                result = self._assert_generation_matches_preview(root, proposals, answers=answers)

                self.assertNotRegex(preview.stdout, r"(?m)^ [yn]$")
                self.assertIn('Recommended Mise request: python = "3.13.7"', result.stderr)
                self.assertIn("Current Mise request: 'python' = \"3.12\"", result.stderr)
                self.assertLess(
                    result.output.index("Detected evidence"), result.output.index("Replace existing Dev Container")
                )
                self.assertLess(
                    result.stderr.index("Replace existing Dev Container"),
                    result.stderr.index("Replace entire file · .devcontainer/devcontainer.json"),
                )
                self.assertLess(
                    result.stderr.index("Replace existing Dev Container"), result.stderr.index("Replace existing Mise")
                )
                self.assertLess(
                    result.stderr.index("Replace existing Mise"), result.stderr.index("Replace entire file · mise.toml")
                )
                self.assertEqual(
                    tomllib.loads((root / "mise.toml").read_text())["tools"]["python"],
                    "3.13.7" if mise == "y" else "3.12",
                )
                self.assertEqual(config.read_bytes() == b'{"name": "existing"}\n', devcontainer == "n")
                self.assertEqual((config.parent / "setup.sh").exists(), devcontainer == "y")

    def test_dry_run_resolves_version_conflicts_with_and_without_a_terminal(self) -> None:
        for interactive in (True, False):
            with (
                self.subTest(interactive=interactive),
                patch("repotainer.commands.main._can_prompt", return_value=interactive),
            ):
                project = self.root / str(interactive)
                self.write_manifest_conflict(project)
                (project / "mise.toml").write_bytes(b"[tools]\n")
                answers = "1\ny\n" if interactive else ""
                preview = self._invoke_dry_run(project, answers=answers)
                if interactive:
                    proposals = self._preview_files(preview)
                    self.assertIn("1. 3.12\n     examples/legacy/pyproject.toml", preview.stderr)
                    self.assertIn("2. 3.13\n     pyproject.toml", preview.stderr)
                    self.assertIn('Selected Mise request: python = "3.12"', preview.stderr)
                    self.assertEqual(proposals[Path("mise.toml")], ("Would replace", b'[tools]\npython = "3.12"\n'))
                    self._assert_generation_matches_preview(project, proposals, answers=answers)
                else:
                    self.assertEqual(preview.exit_code, 2, preview.output)
                    self.assertIn("Candidate: 3.12", preview.stderr)
                    self.assertNotIn("Replace existing", preview.stderr)
                    self.assertNotIn("--- Begin proposed contents ---", preview.stdout)

    def test_dry_run_reports_template_read_failure(self) -> None:
        with patch("repotainer.scaffold.files", return_value=self.root / "missing-resources"):
            result = self._invoke_dry_run(self.root)

        self.assertEqual(result.exit_code, 2, result.output)
        self.assertIn("Scaffold generation failed at bundled template Dockerfile", result.stderr)
        self.assertNotIn("--- Begin proposed contents ---", result.stdout)

    def test_unattended_run_preserves_both_groups_and_reports_recommendation(self) -> None:
        config = self.root / ".devcontainer" / "devcontainer.json"
        config.parent.mkdir()
        config.write_bytes(b"existing container")
        (self.root / "mise.toml").write_bytes(b'[tools]\npython = "3.12"\n')
        (self.root / ".python-version").write_bytes(b"3.13.7\n")
        with patch("repotainer.commands.main._can_prompt", return_value=False):
            result = self.runner.invoke(app, [str(self.root)])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn('Recommended Mise request: python = "3.13.7"', result.stderr)
        self.assertNotIn("Replace existing", result.stderr)
        self.assertIn("No scaffold files changed.", result.stdout)
        self.assertEqual(config.read_bytes(), b"existing container")
        self.assertEqual((self.root / "mise.toml").read_bytes(), b'[tools]\npython = "3.12"\n')

    def test_eof_after_first_replacement_approval_creates_no_files(self) -> None:
        config = self.root / ".devcontainer" / "devcontainer.json"
        config.parent.mkdir()
        config.write_bytes(b"old")
        (self.root / "mise.toml").write_bytes(b"[tools]\n")
        with (
            patch("repotainer.commands.main._can_prompt", return_value=True),
            patch("repotainer.commands.main.write_scaffold") as writer,
        ):
            preview = self._invoke_dry_run(self.root, answers="y\n")
            self.assertEqual(preview.exit_code, 2, preview.output)
            self.assertIn("Scaffold selection cancelled", preview.stderr)
            self.assertNotIn("--- Begin proposed contents ---", preview.stdout)
            result = self.runner.invoke(app, [str(self.root)], input="y\n")
        self.assertEqual(result.exit_code, 2, result.output)
        self.assertIn("Scaffold selection cancelled", result.stderr)
        writer.assert_not_called()
        self.assertEqual(config.read_bytes(), b"old")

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
