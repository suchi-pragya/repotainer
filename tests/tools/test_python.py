import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from repotainer.cli import app
from repotainer.detection import BUILTIN_RULES, detect
from repotainer.detection.model import (
    DetectionResult,
    Diagnostic,
    Evidence,
    ToolEvidence,
)
from repotainer.detection.rules.python_versions import _sweep
from tests.support import CliTestCase, pin, requirement, resolve_builtin


def poetry(value: str, *directory: str) -> Evidence:
    return Evidence(
        (*directory, "pyproject.toml"),
        ("tool", "poetry", "dependencies", "python"),
        value,
        ("python", "poetry-python"),
    )


class PythonVersionTests(unittest.TestCase):
    def test_resolves_supported_declarations(self) -> None:
        cases = (
            ((pin("3.11.9"), requirement("<3.12")), "3.11.9"),
            ((pin("3.12.8"), requirement(">=3.12.5,<3.13")), "3.12.8"),
            ((pin("3.12"), requirement(">=3.12.5,<3.13")), "3.12"),
            ((pin("3.12"),), "3.12"),
            ((requirement("==3.12"),), "3.12.0"),
            ((requirement("==3.12.*"),), "3.12"),
            ((requirement(">=3.12,!=3.12.*"),), "3.13"),
            ((requirement(">=3.12,!=3.*"),), "4.0"),
            ((requirement("<3.12"),), "3.11"),
            ((requirement("<3.13,!=3.12.*"),), "3.11"),
            ((requirement("!=3.12.0,<3.13.0"),), "3.12"),
            ((requirement(">=3.13.4"),), "3.13"),
            ((requirement(">=3.13.4,<3.13.8"),), "3.13.7"),
            ((requirement(">=3.13.4,<3.13.8,!=3.13.7"),), "3.13.6"),
            ((requirement(">3.13.4, <=3.13.5"),), "3.13.5"),
            ((requirement("~=3.12.5"),), "3.12"),
            ((requirement(">=3.12.3,<=3.99999.2"),), "3.12"),
            ((requirement(">=3.12.9,>=3.99999.2"),), "3.99999"),
            ((requirement(">=3.13.4,!=3.13.4"),), "3.13"),
            ((requirement("<=3.13.2"),), "3.13.2"),
            ((requirement(">=3.13,!=3.13.0rc1"),), "3.13"),
        )
        for evidence, expected in cases:
            with self.subTest(evidence=evidence):
                result = resolve_builtin(ToolEvidence("python", evidence))
                self.assertEqual(result.request, expected)
                self.assertEqual(result.diagnostics, ())
                self.assertEqual(result.conflict, ())

    def test_prerelease_selection(self) -> None:
        rc_range = requirement(">=3.15.0rc1,<3.16")
        cases = (
            ((rc_range,), "3.15.0"),
            ((rc_range, pin("3.15.0rc1")), "3.15.0rc1"),
            ((rc_range, pin("3.13.7")), "3.15.0"),
            ((requirement(">=3.14,<3.16"), pin("3.15.0rc1")), "3.15.0rc1"),
            ((requirement("==3.15.0rc1"),), "3.15.0rc1"),
            ((requirement(">=3.15.0rc1,<3.15.0rc3,!=3.15.0rc1"),), "3.15.0rc2"),
            ((requirement(">3.15.0b2,<3.15.0rc1"),), "3.15.0b3"),
            ((requirement("~=3.15.0a1"),), "3.15.0"),
            ((requirement(">=3.15.0rc1,<3.15.0"),), "latest"),
        )
        for evidence, expected in cases:
            with self.subTest(evidence=evidence):
                result = resolve_builtin(ToolEvidence("python", evidence))
                self.assertEqual(result.request, expected)
        result = resolve_builtin(ToolEvidence("python", (rc_range, pin("3.13.7"))))
        self.assertEqual(result.diagnostics[0].ignored, (pin("3.13.7"),))

    def test_warns_when_supported_constraints_yield_no_request(self) -> None:
        for value in ("<4.0", "!=3.13.*", "!=3.13.0rc1", ">=3.13.4,!=3.13.7"):
            with self.subTest(value=value):
                evidence = requirement(value)
                result = resolve_builtin(ToolEvidence("python", (evidence,)))
                self.assertEqual(result.request, "latest")
                self.assertEqual(result.diagnostics[0].evidence, (evidence,))
                self.assertIn("no usable request", result.diagnostics[0].message)

    def test_intersects_many_exclusions_with_one_visit_per_sorted_boundary(self) -> None:
        exclusions = [f"!=3.12.{patch}" for patch in range(999, 0, -2)]
        bounds = (">=3.12.0", "<=3.12.999")
        single_file = (requirement(",".join((*bounds, *exclusions))),)
        many_files = (
            requirement(",".join(bounds)),
            *(requirement(clause, str(index)) for index, clause in enumerate(exclusions)),
        )
        for evidence in (single_file, many_files):
            result = resolve_builtin(ToolEvidence("python", evidence))
            self.assertEqual(result.request, "3.12.998")
        events = [((3, 12, patch, 3, 0), 1 if patch % 2 == 0 else -1) for patch in range(1000)]
        visited = []

        def boundaries():
            for event in events:
                visited.append(event[0])
                yield event

        self.assertEqual(len(_sweep(boundaries(), 1)), 500)
        self.assertEqual(visited, [event[0] for event in events])

    def test_resolves_poetry_constraints(self) -> None:
        cases = (
            ((poetry("^3.11"),), "3.11"),
            ((poetry("^3.11.2"),), "3.11"),
            ((poetry("~3.12"),), "3.12"),
            ((poetry("~3.12.4"),), "3.12"),
            ((poetry("~3"), pin("3.13")), "3.13"),
            ((poetry("3.12.4"),), "3.12.4"),
            ((poetry("3.12"),), "3.12.0"),
            ((poetry("=3.12.4"),), "3.12.4"),
            ((poetry("3.12.*"),), "3.12"),
            ((poetry(">=3.11,<3.13"),), "3.11"),
            ((poetry(">= 3.11 < 3.13,"),), "3.11"),
            ((poetry(">=3.11.*"),), "3.11"),
            ((poetry("<3.13"),), "3.12"),
            ((poetry("^3.11,!=3.11.*"),), "3.12"),
            ((poetry("~3.13 || ~3.11"),), "3.11"),
            ((poetry("~3.11 | ~3.12"), pin("3.12.4")), "3.12.4"),
            ((poetry("<3.12 || ~3.13"),), "3.13"),
            ((poetry("^3.13.0rc1"),), "3.13.0"),
            ((poetry("^3.8"),), "3.8"),
            ((poetry("~2.7 || ^3.6"),), "2.7"),
            ((poetry("^3.8"), requirement(">=3.8")), "3.8"),
            ((poetry("~3.8"),), "3.8"),
            ((poetry("^3.8"), pin("3.9.2")), "3.9.2"),
            ((poetry("<3.9"),), "3.8"),
            # Poetry requires its own constraint to be a subset of requires-python.
            ((poetry(">=3.12,<3.14"), requirement(">=3.10")), "3.12"),
        )
        for evidence, expected in cases:
            with self.subTest(evidence=evidence):
                result = resolve_builtin(ToolEvidence("python", evidence))
                self.assertEqual(result.request, expected)
                self.assertEqual(result.diagnostics, ())
                self.assertEqual(result.conflict, ())

    def test_reports_unusable_poetry_constraints(self) -> None:
        cases = {
            "invalid": ("foo", "3.x", "^3.11.*", "^", "^3.11 ||", "3.10 - 3.12"),
            "unsupported": ("<>3.9", "^3.13rc1", "3.11-dev", "^3.11.2.1", "^3.11 || 3.9.0.post1"),
        }
        for kind, values in cases.items():
            for value in values:
                with self.subTest(value=value):
                    result = resolve_builtin(ToolEvidence("python", (poetry(value), pin("3.12"))))
                    self.assertEqual(result.request, "3.12")
                    self.assertTrue(result.diagnostics[0].message.startswith(f"{kind} version declaration"))

    def test_poetry_constraint_ranks_with_the_manifest(self) -> None:
        set_aside = resolve_builtin(ToolEvidence("python", (poetry("~3.12"), pin("3.13"))))
        self.assertEqual(set_aside.request, "3.12")
        self.assertEqual(set_aside.diagnostics[0].ignored, (pin("3.13"),))

        conflict = resolve_builtin(ToolEvidence("python", (poetry("~3.11", "old"), requirement(">=3.12", "new"))))
        self.assertIsNone(conflict.request)
        self.assertEqual([choice.request for choice in conflict.choices], ["3.12", "3.11"])


class PythonProjectTests(CliTestCase):
    def test_builtins_extract_supported_declarations_and_report_content_failures(self) -> None:
        self.write("blank/.python-version", b" \n\t")
        self.write("multiple/.python-version", b"3.12\n\n3.13\n")
        self.write("blank/pyproject.toml", b'[project]\nrequires-python = "  "\n')
        self.write("missing/pyproject.toml", b"[project]\n[tool]\n")
        self.write("unsupported/pyproject.toml", b"project = false\n[tool]\npoetry = true\n")
        self.write("wrong-type/pyproject.toml", b"[project]\nrequires-python = 313\n")
        self.write("malformed/pyproject.toml", b"[project")
        previous_limit = sys.get_int_max_str_digits()
        self.addCleanup(sys.set_int_max_str_digits, previous_limit)
        sys.set_int_max_str_digits(sys.int_info.default_max_str_digits)
        digits = sys.get_int_max_str_digits() + 1
        self.write("integer-limit/pyproject.toml", b"number = " + b"1" * digits)
        self.write("nesting-limit/pyproject.toml", b"array = " + b"[" * 2000 + b"1" + b"]" * 2000)
        self.write("marked/.python-version", b"\xef\xbb\xbf3.12\r\n")
        self.write("marked-blank/.python-version", b"\xef\xbb\xbf\r\n")
        self.write("encoding/.python-version", b"\xff")
        self.write("encoding/pyproject.toml", b"\xff")
        self.write("valid/pyproject.toml", b'[project]\nrequires-python = " >=3.13 "\n')
        result = detect(self.inventory(), BUILTIN_RULES)

        self.assertEqual(
            result,
            DetectionResult(
                tools=(
                    ToolEvidence(
                        "python",
                        (
                            Evidence(("marked", ".python-version"), value="3.12", source=("python", "version-file")),
                            Evidence(
                                ("valid", "pyproject.toml"),
                                ("project", "requires-python"),
                                " >=3.13 ",
                                ("python", "requires-python"),
                            ),
                        ),
                    ),
                ),
                diagnostics=(
                    Diagnostic(("encoding", ".python-version"), "text", "invalid-utf8"),
                    Diagnostic(("encoding", "pyproject.toml"), "toml", "invalid-utf8"),
                    Diagnostic(("integer-limit", "pyproject.toml"), "toml", "invalid-toml"),
                    Diagnostic(("malformed", "pyproject.toml"), "toml", "invalid-toml"),
                    Diagnostic(("nesting-limit", "pyproject.toml"), "toml", "invalid-toml"),
                ),
            ),
        )

    def test_extracts_the_poetry_python_constraint_with_one_parse(self) -> None:
        self.write("pyproject.toml", b'[tool.poetry.dependencies]\npython = "^3.11"\n')
        inventory = self.inventory()
        with patch("repotainer.detection.readers.tomllib.loads", wraps=tomllib.loads) as parse:
            result = detect(inventory, BUILTIN_RULES)

        parse.assert_called_once()
        presence = Evidence(("pyproject.toml",), ("tool", "poetry"))
        constraint = Evidence(
            ("pyproject.toml",), ("tool", "poetry", "dependencies", "python"), "^3.11", ("python", "poetry-python")
        )
        self.assertEqual(
            result,
            DetectionResult((ToolEvidence("poetry", (presence,)), ToolEvidence("python", (presence, constraint))), ()),
        )

    def test_omits_poetry_python_values_that_declare_no_version(self) -> None:
        values = (b'" "', b'"*"', b"3.11", b'{version = "^3.11"}', b'["^3.11"]')
        for index, value in enumerate(values):
            self.write(f"{index}/pyproject.toml", b"[tool.poetry.dependencies]\npython = " + value + b"\n")
        self.write("absent/pyproject.toml", b'[tool.poetry.dependencies]\nrequests = "*"\n')
        self.write("wrong-type/pyproject.toml", b"[tool.poetry]\ndependencies = true\n")
        result = detect(self.inventory(), BUILTIN_RULES)

        python = next(tool for tool in result.tools if tool.tool == "python")
        self.assertEqual(len(python.evidence), len(values) + 2)
        self.assertEqual({item.field for item in python.evidence}, {("tool", "poetry")})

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


class PlainPythonProjectTests(CliTestCase):
    def test_requirements_and_setup_files_establish_python_without_a_version(self) -> None:
        for name in ("requirements.txt", "setup.py"):
            for folder in ("root", "nested/service"):
                with self.subTest(name=name, folder=folder):
                    project = f"{name}-{folder}"
                    self.write(f"{project}/{name}")
                    _, tools = self.generate(self.root / project.partition("/")[0])
                    self.assertEqual(tools, {"python": "latest"})

    def test_requirements_file_is_never_opened(self) -> None:
        self.write("requirements.txt", b"\xff")
        inventory = self.inventory()
        with patch.object(Path, "open", side_effect=AssertionError("opened requirements.txt")):
            result = detect(inventory, BUILTIN_RULES)
        observations = (Evidence(("requirements.txt",)),)
        self.assertEqual(result, DetectionResult((ToolEvidence("python", observations),), ()))

    def test_other_names_do_not_establish_python(self) -> None:
        for name in ("requirements.md", "requirements-dev.txt", "setup.cfg", "setup.sh", "main.py"):
            self.write(name)
        self.assertEqual(self.evidence("python"), ())

    def test_reads_plain_python_requires(self) -> None:
        cases = {
            "call": ("from setuptools import setup\nsetup(name='a', python_requires='>=3.10')\n", ">=3.10"),
            "module": ("import setuptools\nsetuptools.setup(python_requires='>=3.10')\n", ">=3.10"),
            "main guard": ("if __name__ == '__main__':\n    setup(python_requires='>=3.10')\n", ">=3.10"),
            "joined strings": ("setup(python_requires='>=3.10,'\n      '<3.13')\n", ">=3.10,<3.13"),
            "variable": ("NEEDS = '>=3.10'\nsetup(python_requires=NEEDS)\n", ">=3.10"),
            "same twice": ("setup(python_requires='>=3.10')\nsetup(python_requires='>=3.10')\n", ">=3.10"),
            "byte order mark": ("\ufeffsetup(python_requires='>=3.10')\n", ">=3.10"),
            "old escape": ("P = '\\d'\nsetup(python_requires='>=3.10')\n", ">=3.10"),
            "different calls": (
                "if x:\n    setup(python_requires='>=3.10')\nelse:\n    setup(python_requires='>=3.8')\n",
                None,
            ),
            "comment": ("setup()  # python_requires='>=3.10'\n", None),
            "another call": ("configure(python_requires='>=3.10')\n", None),
            "blank": ("setup(python_requires=' ')\n", None),
            "none": ("setup(python_requires=None)\n", None),
            "python 2": ("print 'hi'\nsetup(python_requires='>=2.7')\n", None),
            "deep nesting": ("setup(python_requires=" + "(" * 5000 + ")" * 5000 + ")\n", None),
        }
        for name, (script, expected) in cases.items():
            with self.subTest(name=name):
                self.write("setup.py", script)
                values = [item.value for item in self.evidence("python") if item.value is not None]
                self.assertEqual(values, [] if expected is None else [expected])

    def test_setup_script_is_never_run(self) -> None:
        marker = self.root / "ran"
        self.write("setup.py", f"open({str(marker)!r}, 'w').close()\nsetup(python_requires='>=3.10')\n")
        _, tools = self.generate()
        self.assertEqual(tools, {"python": "3.10"})
        self.assertFalse(marker.exists())

    def test_code_warns_and_requests_latest(self) -> None:
        for value in ("'>=' + MINIMUM", "f'>={MINIMUM}'", "read('version')", "MINIMUM", "VERSIONS[0]"):
            with self.subTest(value=value):
                self.write("setup.py", f"MINIMUM = '3.9'\nMINIMUM = '3.10'\nsetup(python_requires={value})\n")
                result = self._invoke_dry_run(self.root)
                self.assertIn("Warning: python: unsupported version declaration", result.stderr)
                self.assertIn('python = "latest"', result.stdout)

    def test_precedence(self) -> None:
        manifest = "[project]\nrequires-python = '{}'\n"
        cases = {
            "both-accept": (manifest.format(">=3.10"), ">=3.11", None, "3.11"),
            "pin-in-range": (None, ">=3.10", "3.12.4", "3.12.4"),
            "setup-before-pin": (None, ">=3.12", "3.11", "3.12"),
        }
        for name, (pyproject, script, pinned, expected) in cases.items():
            with self.subTest(name=name):
                self.write(f"{name}/setup.py", f"setup(python_requires={script!r})\n")
                if pyproject:
                    self.write(f"{name}/pyproject.toml", pyproject)
                if pinned:
                    self.write(f"{name}/.python-version", pinned)
                _, tools = self.generate(self.root / name)
                self.assertEqual(tools, {"python": expected})

    def test_disagreement_with_the_manifest_needs_a_decision(self) -> None:
        self.write("pyproject.toml", "[project]\nrequires-python = '>=3.13'\n")
        self.write("setup.py", "setup(python_requires='<3.12')\n")
        result = self.runner.invoke(app, ["--dry-run", str(self.root)])
        self.assertEqual(result.exit_code, 2, result.output)
        for candidate in ("3.13", "3.11"):
            self.assertIn(f"Candidate: {candidate}\n", result.stderr)
