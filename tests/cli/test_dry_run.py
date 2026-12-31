import re
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

from repotainer.cli import app
from tests.support import CliTestCase


class DryRunTests(CliTestCase):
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
        # GitHub Actions turns on colors, which split the option name.
        help_text = re.sub(r"\x1b\[[0-9;]*m", "", self.runner.invoke(app, ["--help"]).stdout)
        self.assertIn("--dry-run", help_text)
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
