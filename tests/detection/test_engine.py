import tomllib
from pathlib import Path
from typing import cast
from unittest.mock import Mock, patch

from repotainer.detection import BUILTIN_RULES, detect
from repotainer.detection.model import (
    DetectionResult,
    Diagnostic,
    EntryKind,
    EntryReader,
    Evidence,
    EvidenceSharing,
    Rule,
    Selector,
    ToolEvidence,
)
from repotainer.detection.rules import BUILTIN_RULES as RULES_PACKAGE_REGISTRY
from repotainer.scanning.inventory import InventoryEntry
from tests.support import ProjectTestCase


def presence(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
    return (("presence", Evidence(entry.relative_path)),)


def text_value(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
    value = reader.read_text(entry)
    if value is None:
        return ()
    return (("text", Evidence(entry.relative_path, value=value)),)


def field_presence(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
    return (("presence", Evidence(entry.relative_path, field=("example",))),)


class EngineTests(ProjectTestCase):
    def test_selector_matching_and_overlaps(self) -> None:
        self.write("app/pyproject.toml")
        self.write("samples/PYPROJECT.TOML")
        self.write("docs/pyproject.toml/README")
        self.write(".python-version")
        self.write("other/NOTES.toml")
        inventory = self.inventory()

        seen: list[tuple[str, ...]] = []

        def record(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
            seen.append(entry.relative_path)
            return presence(entry, reader)

        combined = Rule(
            "combined",
            (
                Selector(filename="pyproject.toml"),
                Selector(path=("app", "pyproject.toml"), kind="file", extension=".toml"),
                Selector(directory_name="pyproject.toml"),
                Selector(filename=".python-version"),
                Selector(extension=".toml"),
                Selector(path=("samples", "PYPROJECT.TOML"), extension=".toml"),
            ),
            record,
        )
        second = Rule("second", (Selector(filename="pyproject.toml"),), field_presence)
        result = detect(inventory, (combined, second))

        self.assertEqual(
            seen,
            [(".python-version",), ("app", "pyproject.toml"), ("docs", "pyproject.toml"), ("other", "NOTES.toml")],
        )
        self.assertEqual(
            result.tools,
            (
                ToolEvidence(
                    "presence",
                    (
                        Evidence((".python-version",)),
                        Evidence(("app", "pyproject.toml")),
                        Evidence(("app", "pyproject.toml"), field=("example",)),
                        Evidence(("docs", "pyproject.toml")),
                        Evidence(("other", "NOTES.toml")),
                    ),
                ),
            ),
        )

    def test_invalid_registrations_fail_before_evaluation(self) -> None:
        self.write("config.toml")
        inventory = self.inventory()
        valid = Rule("valid", (Selector(extension=".toml"),), presence)
        invalid_selectors = (
            Selector(),
            Selector(kind="file"),
            Selector(filename="config.toml", directory_name="config.toml"),
            Selector(filename="config.toml", kind="directory"),
            Selector(directory_name="config.toml", extension=".toml"),
            Selector(path=()),
            Selector(path=("..", "config.toml")),
            Selector(filename="nested/config.toml"),
            Selector(extension="toml"),
            Selector(path=("config.toml",), kind=cast("EntryKind", "other")),
        )
        for selector in invalid_selectors:
            with self.subTest(selector=selector), self.assertRaises(ValueError):
                detect(inventory, (valid, Rule("invalid", (selector,), presence)))
        for rules in ((valid, valid), (Rule("", valid.selectors, presence),), (Rule("empty", (), presence),)):
            with self.subTest(rules=rules), self.assertRaises(ValueError):
                detect(inventory, rules)

    def test_invalid_sharing_fails_before_evaluation(self) -> None:
        self.write("source.txt")
        inventory = self.inventory()
        selectors = (Selector(filename="source.txt"),)
        evaluate = Mock(side_effect=AssertionError("evaluated before registry validation"))
        valid = Rule("valid", selectors, evaluate)
        for sharing in (
            EvidenceSharing("", ("source",)),
            EvidenceSharing("receiver", ()),
            EvidenceSharing("receiver", ("source", "")),
        ):
            invalid = Rule("invalid-sharing", selectors, evaluate, evidence_sharing=sharing)
            with self.subTest(sharing=sharing), self.assertRaisesRegex(ValueError, "invalid-sharing"):
                detect(inventory, (valid, invalid))
        evaluate.assert_not_called()

    def test_rejects_reader_requests_and_evidence_outside_match(self) -> None:
        self.write("config.toml")
        self.write("other.toml")
        (self.root / "assets").mkdir()
        inventory = self.inventory()
        other = InventoryEntry(("other.toml",), "file", ".toml")

        def read_other(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
            reader.read_text(other)
            return ()

        def cite_other(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
            return presence(other, reader)

        for rule in (
            Rule("reader", (Selector(filename="config.toml"),), read_other),
            Rule("citation", (Selector(filename="config.toml"),), cite_other),
            Rule("directory", (Selector(directory_name="assets"),), text_value),
        ):
            with self.subTest(rule=rule.id), self.assertRaises(ValueError):
                detect(inventory, (rule,))

    def test_evidence_and_diagnostics_are_independent_of_registration_order(self) -> None:
        self.write("app/manifest.toml")
        self.write("samples/manifest.toml")
        self.write("b.toml", b"\xff")
        self.write("a.toml", b"[")
        inventory = self.inventory()
        selector = (Selector(filename="manifest.toml"),)

        def recorded(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
            return (
                ("presence", Evidence(entry.relative_path, ("example",), "same")),
                ("presence", Evidence(entry.relative_path, ("example",))),
                ("another-tool", Evidence(entry.relative_path, ("example",), "same")),
            )

        def malformed(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
            self.assertIsNone(reader.read_toml(entry))
            return ()

        rules = (
            Rule("presence-copy", selector, presence),
            Rule("field", selector, recorded),
            Rule("error", (Selector(filename="b.toml"), Selector(filename="a.toml")), malformed),
            Rule("presence", selector, presence),
            Rule("text-error", (Selector(filename="b.toml"),), text_value),
        )
        expected = DetectionResult(
            tools=(
                ToolEvidence(
                    "another-tool",
                    tuple(Evidence((folder, "manifest.toml"), ("example",), "same") for folder in ("app", "samples")),
                ),
                ToolEvidence(
                    "presence",
                    tuple(
                        record
                        for folder in ("app", "samples")
                        for record in (
                            Evidence((folder, "manifest.toml")),
                            Evidence((folder, "manifest.toml"), ("example",)),
                            Evidence((folder, "manifest.toml"), ("example",), "same"),
                        )
                    ),
                ),
            ),
            diagnostics=(
                Diagnostic(("a.toml",), "toml", "invalid-toml"),
                Diagnostic(("b.toml",), "text", "invalid-utf8"),
                Diagnostic(("b.toml",), "toml", "invalid-utf8"),
            ),
        )
        self.assertEqual(detect(inventory, rules), expected)
        self.assertEqual(detect(inventory, tuple(reversed(rules))), expected)

    def test_receivers_share_evidence_from_independent_rules(self) -> None:
        self.write("first.txt")
        self.write("second.txt")
        inventory = self.inventory()
        first = Evidence(("first.txt",))
        second = Evidence(("second.txt",), ("example",))
        second_value = Evidence(("second.txt",), ("example",), "explicit")

        def additional_source(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
            return (("presence", second), ("presence", second_value), ("other-tool", second))

        def receiver_evidence(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
            return (("first-receiver", first),)

        source = Rule("first-indicator", (Selector(filename="first.txt"),), presence)
        caller_source = Rule("additional-indicator", (Selector(filename="second.txt"),), additional_source)
        receiver = Rule(
            "first-receiver-rule",
            source.selectors,
            receiver_evidence,
            evidence_sharing=EvidenceSharing("first-receiver", ("presence",)),
        )
        unmatched_receiver = Rule(
            "second-receiver-rule",
            (Selector(filename="absent.txt"),),
            presence,
            evidence_sharing=EvidenceSharing("second-receiver", ("presence",)),
        )

        result = detect(inventory, (source, receiver, unmatched_receiver, caller_source))
        observations = (first, second, second_value)
        self.assertEqual(
            result.tools,
            (
                ToolEvidence("first-receiver", observations),
                ToolEvidence("other-tool", (second,)),
                ToolEvidence("presence", observations),
                ToolEvidence("second-receiver", observations),
            ),
        )
        source_group = result.tools[2]
        self.assertIs(result.tools[3].evidence[2], source_group.evidence[2])
        self.assertEqual(detect(inventory, (source, receiver, caller_source)).tools, result.tools[:-1])

    def test_sharing_uses_direct_evidence_only(self) -> None:
        self.write("source.txt")
        inventory = self.inventory()
        unmatched = (Selector(filename="absent.txt"),)
        rules = (
            Rule("source", (Selector(filename="source.txt"),), presence),
            Rule("middle", unmatched, presence, evidence_sharing=EvidenceSharing("middle", ("presence", "presence"))),
            Rule("middle-copy", unmatched, presence, evidence_sharing=EvidenceSharing("middle", ("presence",))),
            Rule("last", unmatched, presence, evidence_sharing=EvidenceSharing("last", ("middle", "missing"))),
            Rule("cycle", unmatched, presence, evidence_sharing=EvidenceSharing("presence", ("middle", "presence"))),
        )
        observations = (Evidence(("source.txt",)),)
        expected = DetectionResult((ToolEvidence("middle", observations), ToolEvidence("presence", observations)), ())
        self.assertEqual(detect(inventory, rules), expected)
        self.assertEqual(detect(inventory, tuple(reversed(rules))), expected)

    def test_builtins_consume_actual_inventory_and_preserve_all_sources(self) -> None:
        self.write(".gitignore", b"ignored/\n")
        self.write("ignored/pyproject.toml", b"[")
        self.write("app/.python-version", b"\n  3.12  \n")
        manifest = self.write("app/pyproject.toml", b'[project]\nrequires-python = ">=3.13"\n[tool.poetry]\n')
        samples = self.write("samples/pyproject.toml", b'[project]\nrequires-python = ">=3.13"\n')
        version_file = self.root / "app" / ".python-version"
        self.write("app/uv.lock", b"\xff")
        self.write("other.txt", b"unmatched")
        inventory = self.inventory()

        opened: list[Path] = []
        open_path = Path.open

        def record_open(path: Path, *args, **kwargs):
            opened.append(path)
            return open_path(path, *args, **kwargs)

        with (
            patch.object(Path, "open", autospec=True, side_effect=record_open),
            patch("repotainer.detection.readers.tomllib.loads", wraps=tomllib.loads) as parse,
        ):
            result = detect(inventory, BUILTIN_RULES)
        self.assertEqual(opened, [version_file, manifest, samples])
        self.assertEqual(parse.call_count, 2)
        self.assertEqual(
            result,
            DetectionResult(
                tools=(
                    ToolEvidence("poetry", (Evidence(("app", "pyproject.toml"), ("tool", "poetry")),)),
                    ToolEvidence(
                        "python",
                        (
                            Evidence(("app", ".python-version"), value="3.12", source=("python", "version-file")),
                            Evidence(
                                ("app", "pyproject.toml"),
                                ("project", "requires-python"),
                                ">=3.13",
                                ("python", "requires-python"),
                            ),
                            Evidence(("app", "pyproject.toml"), ("tool", "poetry")),
                            Evidence(("app", "uv.lock")),
                            Evidence(
                                ("samples", "pyproject.toml"),
                                ("project", "requires-python"),
                                ">=3.13",
                                ("python", "requires-python"),
                            ),
                        ),
                    ),
                    ToolEvidence("uv", (Evidence(("app", "uv.lock")),)),
                ),
                diagnostics=(),
            ),
        )

    def test_empty_inventory_and_test_only_rule(self) -> None:
        self.assertIs(BUILTIN_RULES, RULES_PACKAGE_REGISTRY)
        self.assertEqual(detect(self.inventory(), BUILTIN_RULES), DetectionResult((), ()))
        self.write("example.mod")
        inventory = self.inventory()

        def example_module(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
            return (("example", Evidence(entry.relative_path)),)

        example_rule = Rule("example-module", (Selector(filename="example.mod"),), example_module)
        with patch.object(Path, "open", side_effect=AssertionError("presence rule opened the file")):
            result = detect(inventory, (*BUILTIN_RULES, example_rule))
            self.assertEqual(detect(inventory, BUILTIN_RULES), DetectionResult((), ()))
        self.assertEqual(result, DetectionResult((ToolEvidence("example", (Evidence(("example.mod",)),)),), ()))
