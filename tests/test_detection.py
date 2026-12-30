import sys
import tempfile
import tomllib
import unittest
from collections.abc import Mapping
from pathlib import Path
from typing import cast
from unittest.mock import Mock, patch

from repotainer.detection import BUILTIN_RULES, ToolRegistry, detect
from repotainer.detection.model import (
    DetectionResult,
    Diagnostic,
    EntryKind,
    EntryReader,
    Evidence,
    EvidenceSharing,
    InstallationPolicy,
    Rule,
    Selector,
    TomlValue,
    ToolDefinition,
    ToolEvidence,
    VersionOperations,
    VersionSource,
)
from repotainer.detection.readers import FILE_SIZE_LIMIT
from repotainer.detection.rules import BUILTIN_RULES as RULES_PACKAGE_REGISTRY
from repotainer.scanning.inventory import Inventory, InventoryEntry, scan_inventory
from repotainer.version_resolution import resolve_tool


def presence(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
    return (("presence", Evidence(entry.relative_path)),)


def text_value(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
    value = reader.read_text(entry)
    if value is None:
        return ()
    return (("text", Evidence(entry.relative_path, value=value)),)


def field_presence(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
    return (("presence", Evidence(entry.relative_path, field=("example",))),)


class DetectionTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp).resolve()

    def write(self, name: str, content: bytes = b"") -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def inventory(self) -> Inventory:
        result = scan_inventory(self.root, lambda root, threshold: False)
        assert result is not None
        return result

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

    def test_shared_read_is_immutable_and_scoped_to_invocation(self) -> None:
        config = self.write("config.toml", b'title = "first"\n[nested]\nitems = [{ name = "x" }]\n')
        self.write("presence.toml")
        inventory = self.inventory()

        def manifest(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
            parsed = reader.read_toml(entry)
            assert parsed is not None
            nested = cast("Mapping[str, TomlValue]", parsed["nested"])
            items = cast("tuple[Mapping[str, TomlValue], ...]", nested["items"])
            self.assertIsInstance(items, tuple)
            with self.assertRaises(TypeError):
                cast("dict[str, TomlValue]", items[0])["name"] = "changed"
            with self.assertRaises(TypeError):
                cast("dict[str, TomlValue]", parsed)["title"] = "changed"
            return (("config", Evidence(entry.relative_path, ("title",), cast("str", parsed["title"]))),)

        rules = (
            Rule("first", (Selector(filename="config.toml"),), manifest),
            Rule("second", (Selector(filename="config.toml"),), manifest),
            Rule("text", (Selector(filename="config.toml"),), text_value),
            Rule("presence", (Selector(filename="presence.toml"),), presence),
        )
        opened: list[Path] = []
        open_path = Path.open

        def record_open(path: Path, *args, **kwargs):
            opened.append(path)
            return open_path(path, *args, **kwargs)

        with (
            patch.object(Path, "open", autospec=True, side_effect=record_open),
            patch("repotainer.detection.readers.tomllib.loads", wraps=tomllib.loads) as parse,
        ):
            first = detect(inventory, rules)
        self.assertEqual(opened, [config])
        self.assertEqual(parse.call_count, 1)
        self.assertEqual(first.tools[0].evidence[0].value, "first")
        config.write_bytes(b'title = "second"\n[nested]\nitems = [{ name = "x" }]\n')
        self.assertEqual(detect(inventory, rules).tools[0].evidence[0].value, "second")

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

    def test_read_size_limit_preserves_other_results(self) -> None:
        self.write("exact.toml", b" " * FILE_SIZE_LIMIT)
        self.write("over.toml", b"\xff" * (FILE_SIZE_LIMIT + 1))
        self.write("valid.toml", b"title = 'kept'")
        inventory = self.inventory()

        def manifest(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
            if reader.read_toml(entry) is None:
                return ()
            return (("config", Evidence(entry.relative_path)),)

        with patch("repotainer.detection.readers.tomllib.loads", wraps=tomllib.loads) as parse:
            result = detect(inventory, (Rule("manifest", (Selector(extension=".toml"),), manifest),))
        self.assertEqual(parse.call_count, 2)
        self.assertEqual(
            result.tools, (ToolEvidence("config", (Evidence(("exact.toml",)), Evidence(("valid.toml",)))),)
        )
        self.assertEqual(result.diagnostics, (Diagnostic(("over.toml",), "toml", "too-large"),))

    def test_reports_disappeared_file_and_unreadable_file(self) -> None:
        missing = self.write("missing.txt")
        unreadable = self.write("unreadable.txt")
        self.write("valid.txt", b"kept")
        inventory = self.inventory()
        missing.unlink()
        open_path = Path.open

        def open_or_deny(path: Path, *args, **kwargs):
            if path == unreadable:
                raise PermissionError("fixture")
            return open_path(path, *args, **kwargs)

        with patch.object(Path, "open", autospec=True, side_effect=open_or_deny):
            result = detect(inventory, (Rule("text", (Selector(extension=".txt"),), text_value),))
        self.assertEqual(result.tools, (ToolEvidence("text", (Evidence(("valid.txt",), value="kept"),)),))
        self.assertEqual(
            result.diagnostics,
            (Diagnostic(("missing.txt",), "text", "missing"), Diagnostic(("unreadable.txt",), "text", "read-error")),
        )

    def test_rejects_replacement_links_without_opening_them(self) -> None:
        excluded = self.write(".venv/excluded.txt", b"excluded")
        replaced_file = self.write("replace.txt", b"original")
        replaced_child = self.write("parent/child.txt", b"original")
        self.write("valid.txt", b"kept")
        outside = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        (outside / "child.txt").write_bytes(b"outside")
        inventory = self.inventory()

        replaced_file.unlink()
        replaced_child.unlink()
        replaced_child.parent.rmdir()
        try:
            replaced_file.symlink_to(excluded)
            replaced_child.parent.symlink_to(outside, target_is_directory=True)
        except OSError, NotImplementedError:
            self.skipTest("symlink creation unavailable")

        result = detect(inventory, (Rule("text", (Selector(extension=".txt"),), text_value),))
        self.assertEqual(result.tools, (ToolEvidence("text", (Evidence(("valid.txt",), value="kept"),)),))
        self.assertEqual(
            result.diagnostics,
            (
                Diagnostic(("parent", "child.txt"), "text", "rejected-path"),
                Diagnostic(("replace.txt",), "text", "rejected-path"),
            ),
        )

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

    def test_uv_alone_contributes_python_evidence_without_opening_the_lockfile(self) -> None:
        self.write("uv.lock", b"\xff")
        inventory = self.inventory()
        with patch.object(Path, "open", side_effect=AssertionError("opened the uv lockfile")):
            result = detect(inventory, BUILTIN_RULES)

        observations = (Evidence(("uv.lock",)),)
        self.assertEqual(
            result, DetectionResult((ToolEvidence("python", observations), ToolEvidence("uv", observations)), ())
        )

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

    def test_poetry_lockfile_contributes_python_evidence_without_being_opened(self) -> None:
        self.write("poetry.lock", b"\xff")
        inventory = self.inventory()
        with patch.object(Path, "open", side_effect=AssertionError("opened the Poetry lockfile")):
            result = detect(inventory, BUILTIN_RULES)

        observations = (Evidence(("poetry.lock",)),)
        self.assertEqual(
            result, DetectionResult((ToolEvidence("poetry", observations), ToolEvidence("python", observations)), ())
        )

    def test_toml_ignores_one_leading_byte_order_mark(self) -> None:
        manifest = b'[project]\nrequires-python = ">=3.12"\n[tool.poetry]\n'
        self.write("plain/pyproject.toml", manifest)
        self.write("marked/pyproject.toml", b"\xef\xbb\xbf" + manifest)
        self.write("twice/pyproject.toml", b"\xef\xbb\xbf\xef\xbb\xbf" + manifest)
        result = detect(self.inventory(), BUILTIN_RULES)

        found = {tool.tool: {(item.path[0], item.field, item.value) for item in tool.evidence} for tool in result.tools}
        poetry = {(name, ("tool", "poetry"), None) for name in ("plain", "marked")}
        python = {(name, ("project", "requires-python"), ">=3.12") for name in ("plain", "marked")}
        self.assertEqual(found, {"poetry": poetry, "python": python | poetry})
        self.assertEqual(result.diagnostics, (Diagnostic(("twice", "pyproject.toml"), "toml", "invalid-toml"),))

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

    def test_colliding_local_source_ids_keep_their_owner_when_shared(self) -> None:
        self.write("shared.txt")
        operations = VersionOperations(lambda constraints: constraints[0], lambda constraint, _: constraint)

        def definition(name: str, presence_from: tuple[str, ...] = ()) -> ToolDefinition:
            def extract(entry: InventoryEntry, reader: EntryReader) -> Evidence:
                return Evidence(entry.relative_path, value=f"{name}-version")

            version_source = VersionSource("same-id", Selector(filename="shared.txt"), extract, str)
            policy = InstallationPolicy(
                lambda value: value in {"latest", f"{name}-version"}, ((version_source,),), operations
            )
            return ToolDefinition(name, name, presence_from=presence_from, installation=policy)

        owner = definition("owner")
        receiver = definition("receiver", ("owner",))
        expected_shared = Evidence(("shared.txt",), value="owner-version", source=("owner", "same-id"))
        results = []
        for definitions in ((owner, receiver), (receiver, owner)):
            registry = ToolRegistry(definitions)
            result = detect(self.inventory(), registry.rules)
            results.append(result)
            owner_evidence, receiver_evidence = result.tools
            self.assertEqual(owner_evidence.evidence, (expected_shared,))
            self.assertIn(expected_shared, receiver_evidence.evidence)
            for tool, evidence in zip((owner, receiver), result.tools, strict=True):
                assert tool.installation is not None
                resolution = resolve_tool(evidence, tool.installation)
                self.assertEqual(resolution.request, f"{tool.id}-version")
                self.assertEqual(resolution.diagnostics, ())
        self.assertEqual(results[0], results[1])

    def test_registry_validates_labels_fallbacks_and_source_assignments(self) -> None:
        def extract(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
            return None

        version_source = VersionSource("pin", Selector(filename="version.txt"), extract, str)
        operations = VersionOperations(lambda constraints: constraints[0], lambda constraint, _: constraint)
        duplicated = InstallationPolicy(lambda _: True, ((version_source,), (version_source,)), operations)
        for definition, message in (
            (ToolDefinition("x", " "), "nonblank display label"),
            (ToolDefinition("x", "X", installation=InstallationPolicy(lambda _: False)), "policy must accept"),
            (ToolDefinition("x", "X", installation=duplicated), "duplicate version source ID"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                ToolRegistry((definition,))

    def test_empty_inventory_and_test_only_go_rule(self) -> None:
        self.assertIs(BUILTIN_RULES, RULES_PACKAGE_REGISTRY)
        self.assertEqual(detect(self.inventory(), BUILTIN_RULES), DetectionResult((), ()))
        self.write("go.mod")
        inventory = self.inventory()

        def go_module(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
            return (("go", Evidence(entry.relative_path)),)

        go_rule = Rule("go-module", (Selector(filename="go.mod"),), go_module)
        with patch.object(Path, "open", side_effect=AssertionError("presence rule opened the file")):
            result = detect(inventory, (*BUILTIN_RULES, go_rule))
            self.assertEqual(detect(inventory, BUILTIN_RULES), DetectionResult((), ()))
        self.assertEqual(result, DetectionResult((ToolEvidence("go", (Evidence(("go.mod",)),)),), ()))
