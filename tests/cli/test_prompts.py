import re
import tomllib
from pathlib import Path
from unittest.mock import patch

from repotainer.cli import app
from repotainer.detection import ToolRegistry
from repotainer.detection.model import (
    EntryReader,
    Evidence,
    InstallationPolicy,
    Selector,
    ToolDefinition,
    VersionOperations,
    VersionSource,
)
from repotainer.scanning.inventory import InventoryEntry
from tests.support import CliTestCase


class PromptTests(CliTestCase):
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
