import tempfile
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import cast
from unittest.mock import patch

from repotainer.detection import BUILTIN_RULES, detect
from repotainer.detection.model import (
    Diagnostic,
    EntryReader,
    Evidence,
    Rule,
    Selector,
    TomlValue,
    ToolEvidence,
)
from repotainer.detection.readers import FILE_SIZE_LIMIT, START_SIZE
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


class ReaderTests(ProjectTestCase):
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

    def test_start_ignores_the_size_limit_and_a_split_character(self) -> None:
        self.write("cut", b"a" * (START_SIZE - 1) + "é".encode() * FILE_SIZE_LIMIT)
        self.write("damaged", b"\xff")

        def start(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
            return (("start", Evidence(entry.relative_path, value=reader.read_start(entry))),)

        result = detect(
            self.inventory(), (Rule("start", (Selector(filename="cut"), Selector(filename="damaged")), start),)
        )
        self.assertEqual([item.value for item in result.tools[0].evidence], ["a" * (START_SIZE - 1), None])
        self.assertEqual(result.diagnostics, (Diagnostic(("damaged",), "text", "invalid-utf8"),))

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

    def test_json_failures_keep_presence_and_report_once(self) -> None:
        contents = {
            "array": b"[]",
            "null": b"null",
            "constant": b'{"a": NaN}',
            "encoding": b"\xff",
            "large": b" " * (1024 * 1024 + 1),
            "malformed": b'{"engines": {"node": "22"},}',
            "nested": b'{"a": ' + b"[" * 200_000 + b"]" * 200_000 + b"}",
            "digits": b'{"a": ' + b"1" * 5000 + b"}",
        }
        for name, content in contents.items():
            self.write(f"{name}/package.json", content)
        result = self.detect()
        paths = [(name, "package.json") for name in sorted(contents)]
        self.assertEqual(result.tools, (ToolEvidence("node", tuple(map(Evidence, paths))),))
        reasons = {
            "array": "expected-object",
            "null": "expected-object",
            "encoding": "invalid-utf8",
            "large": "too-large",
        }
        self.assertEqual(
            result.diagnostics,
            tuple(Diagnostic(path, "json", reasons.get(path[0], "invalid-json")) for path in paths),
        )

    def test_xml_reads_declared_encodings_and_reports_failures_once(self) -> None:
        contents = {
            "latin": '<?xml version="1.0" encoding="ISO-8859-1"?><project>é</project>'.encode("latin-1"),
            "marked": b"\xef\xbb\xbf<project/>",
            "encoding": b"<project>\xff</project>",
            "entity": b'<!DOCTYPE project [<!ENTITY a "b">]><project>&a;</project>',
            "large": b" " * (FILE_SIZE_LIMIT + 1),
            "malformed": b"<project>",
            "unknown": b'<?xml version="1.0" encoding="no-such-encoding"?><project/>',
        }
        for name, content in contents.items():
            self.write(f"{name}.xml", content)

        def root(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
            element = reader.read_xml(entry)
            self.assertIs(reader.read_xml(entry), element)
            return () if element is None else (("xml", Evidence(entry.relative_path, value=element.text)),)

        result = detect(self.inventory(), (Rule("xml", (Selector(extension=".xml"),), root),))
        self.assertEqual(
            result.tools, (ToolEvidence("xml", (Evidence(("latin.xml",), value="é"), Evidence(("marked.xml",)))),)
        )
        self.assertEqual(
            result.diagnostics,
            tuple(
                Diagnostic((f"{name}.xml",), "xml", "too-large" if name == "large" else "invalid-xml")
                for name in ("encoding", "entity", "large", "malformed", "unknown")
            ),
        )
