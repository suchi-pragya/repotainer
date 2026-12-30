import json
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from typer.testing import CliRunner, Result

from repotainer.cli import app
from repotainer.detection import BUILTIN_REGISTRY, BUILTIN_RULES, detect
from repotainer.detection.model import DetectionResult, Diagnostic, Evidence, ParseFailure, ToolEvidence
from repotainer.detection.rules.node_versions import (
    LTS_FLOOR,
    Constraint,
    parse_node_version,
    parse_nvmrc,
    parse_range,
    validate_request,
)
from repotainer.scanning.inventory import scan_inventory
from repotainer.version_resolution import VersionChoice, VersionResolution, resolve_tool


def nvmrc(value: str, *directory: str) -> Evidence:
    return Evidence((*directory, ".nvmrc"), value=value, source=("node", "nvmrc"))


def node_version(value: str, *directory: str) -> Evidence:
    return Evidence((*directory, ".node-version"), value=value, source=("node", "node-version"))


def runtime(value: str, *directory: str) -> Evidence:
    return Evidence((*directory, "package.json"), ("devEngines", "runtime"), value, ("node", "dev-engines"))


def engines(value: str, *directory: str) -> Evidence:
    return Evidence((*directory, "package.json"), ("engines", "node"), value, ("node", "engines"))


def resolve(*evidence: Evidence) -> VersionResolution:
    tool = BUILTIN_REGISTRY.get("node")
    assert tool is not None and tool.installation is not None
    return resolve_tool(ToolEvidence("node", evidence), tool.installation)


def accepts(constraint: Constraint | ParseFailure, version: str) -> bool:
    assert isinstance(constraint, Constraint), constraint
    major, minor, patch = map(int, version.split("."))
    return any(start <= (major, minor, patch) < end for start, end in constraint.intervals)


class NodeVersionTests(unittest.TestCase):
    def test_range_membership_follows_node_semver(self) -> None:
        cases = (
            ("22", "22.0.0 22.99.9", "21.9.9 23.0.0"),
            ("v22.11.x", "22.11.0 22.11.9", "22.10.9 22.12.0"),
            ("=22.11.0", "22.11.0", "22.11.1"),
            ("22.11.0+build.5", "22.11.0", "22.11.1"),
            ("<=22", "0.0.0 22.99.9", "23.0.0"),
            ("<=22.11", "22.11.9", "22.12.0"),
            (">22", "23.0.0", "22.99.9"),
            (">22.11", "22.12.0", "22.11.9"),
            (">22.11.0", "22.11.1", "22.11.0"),
            ("<22", "21.9.9", "22.0.0"),
            (">= 18.17 < 21", "18.17.0 20.9.9", "18.16.9 21.0.0"),
            ("^22.12", "22.12.0 22.99.9", "22.11.9 23.0.0"),
            ("^ 0.12.3", "0.12.3 0.12.9", "0.12.2 0.13.0"),
            ("^0.0.3", "0.0.3", "0.0.2 0.0.4"),
            ("^0.0", "0.0.9", "0.1.0"),
            ("^0", "0.99.0", "1.0.0"),
            ("~22.11.1", "22.11.1 22.11.9", "22.11.0 22.12.0"),
            ("~22", "22.99.0", "23.0.0"),
            ("~>22.11", "22.11.0", "22.12.0"),
            ("18 - 20", "18.0.0 20.99.9", "17.9.9 21.0.0"),
            ("18.1 - 20.2.3", "18.1.0 20.2.3", "18.0.9 20.2.4"),
            ("^18.18.0 || ^20.9.0 || >=21.1.0", "18.18.0 20.9.0 21.1.0 30.0.0", "19.0.0 21.0.9"),
            ("*", "0.0.0 99.0.0", ""),
            ("20 ||", "0.0.0 99.0.0", ""),
            (">*", "", "0.0.0 99.0.0"),
            (">=22 <20", "", "20.0.0 22.0.0"),
        )
        for value, allowed, rejected in cases:
            with self.subTest(value=value):
                parsed = parse_range(value)
                for version in allowed.split():
                    self.assertTrue(accepts(parsed, version), version)
                for version in rejected.split():
                    self.assertFalse(accepts(parsed, version), version)

    def test_classifies_unusable_values(self) -> None:
        unsupported = (
            *((parse_range, value) for value in (">=22.0.0-rc.1", "20 || 22.0.0-rc.1", "^22.0.0-0")),
            *((parse_nvmrc, value) for value in ("lts/-1", "lts/zinc", "system", "iojs", "iojs-v3.3.1", "stable")),
            (parse_nvmrc, "v22.0.0-rc.1"),
            *((parse_node_version, value) for value in ("lts/*", "lts/jod", "node", "22.0.0-rc.1", "node-22.11.0")),
        )
        invalid = (
            *(
                (parse_range, value)
                for value in (
                    "banana",
                    "lts/*",
                    "022",
                    "22.",
                    "20, 22",
                    "20 | 22",
                    ">=20<22",
                    "x.1",
                    ">",
                    "22 -",
                    "< = 20",
                )
            ),
            (parse_range, "20 || banana || 22.0.0-rc.1"),
            (parse_range, "9" * 5000),
            *((parse_nvmrc, value) for value in ("banana", "lts/Jod", "lts/", ">=22", "22.x", "22\n20", "v022")),
            *((parse_node_version, value) for value in ("^22", "9" * 5000, "vv22", "22.1.2.3")),
        )
        for expected, cases in ((ParseFailure.UNSUPPORTED, unsupported), (ParseFailure.INVALID, invalid)):
            for parse, value in cases:
                with self.subTest(parse=parse.__name__, value=value[:40]):
                    self.assertEqual(parse(value), expected)

    def test_selects_requests_without_diagnostics(self) -> None:
        floor = ".".join(map(str, LTS_FLOOR))
        cases = (
            # Exact pins and series
            ((engines(">=20"), nvmrc("22.11.0")), "22.11.0"),
            ((engines("^22.12"), nvmrc("22")), "22"),
            ((node_version("v22.11"),), "22.11"),
            ((node_version("22"), nvmrc("22.11.0"), runtime("^22.4.0")), "22.11.0"),
            ((engines("22.11.0"),), "22.11.0"),
            # Open-ended ranges
            ((engines(">=18"),), "lts"),
            ((engines("*"),), "lts"),
            ((engines("^20.19.0 || >=22.12.0"),), "lts"),
            ((engines(f">={floor}"),), "lts"),
            ((engines(f">{floor}"),), "26"),
            ((engines(">=27"),), "27"),
            ((engines(">=28.2"),), "28"),
            ((engines("^18 || >=28"),), "18"),
            # Bounded ranges
            ((engines("^20 || ^22"),), "22"),
            ((engines(">=20 <24"),), "22"),
            ((engines("^21 || ^23"),), "23"),
            ((engines("^20 || ^23"),), "20"),
            ((engines(">=18 <40"),), "26"),
            ((engines("^28 || ^30"),), "28"),
            ((engines("^0.12 || ^5"),), "5"),
            ((engines("^0.12"),), "0.12"),
            ((engines("<1"),), "0"),
            # Bounds inside a release line
            ((engines(">=20 <22.12"),), "22.11"),
            ((engines(">=20 <=22.11.0"),), "22.11.0"),
            ((engines(">=20 <22.11.3"),), "22.11.2"),
            ((engines(">=20 <22.0.0"),), "20"),
            ((engines(">=22 <22.12"), nvmrc("22")), "22.11"),
            ((engines("22.1 || 22.5"),), "22.5"),
            # Bounds past the newest known release in a line
            ((engines(">=18 <=22.99.99"),), "22"),
            ((engines(">=20 <24.50"),), "24"),
            ((engines(">=16 <=18.20.9"),), "18"),
            ((engines(">=16 <=18.20.8"),), "18.20.8"),
            ((engines(">=16 <18.21"),), "18.20"),
            ((engines(">=16 <18.22"),), "18"),
            ((engines(">=22 <22.99"), nvmrc("22")), "22"),
            ((engines(">=24.50 <24.60"),), "24.59"),
            # Aliases
            ((nvmrc("node"),), "latest"),
            ((nvmrc("lts/*"),), "lts"),
            ((nvmrc("lts/jod"),), "22"),
            ((nvmrc("lts/jod"), engines(">=22.12")), "22"),
            ((nvmrc("lts/*"), engines(">=20")), "lts"),
            ((nvmrc("node"), engines(">=20")), "latest"),
            ((nvmrc("lts/*"), nvmrc("lts/*", "nested")), "lts"),
        )
        for evidence, expected in cases:
            for observations in (evidence, evidence[::-1]):
                with self.subTest(evidence=observations):
                    result = resolve(*observations)
                    self.assertEqual((result.request, result.diagnostics, result.conflict), (expected, (), ()))
                    self.assertTrue(validate_request(expected))

    def test_lines_that_were_never_released_have_no_request(self) -> None:
        result = resolve(engines("1 - 3"))
        self.assertEqual(result.request, "latest")
        self.assertIn("no usable request", result.diagnostics[0].message)

    def test_first_tier_sets_conflicting_engines_aside(self) -> None:
        cases = (
            (nvmrc("20.11.0"), engines(">=22"), "20.11.0"),
            (nvmrc("20", "old"), engines(">=22"), "20"),
            (node_version("20"), engines(">=22"), "20"),
            (runtime("^20"), engines(">=22"), "20"),
            # An alias could move outside each of these ranges.
            (nvmrc("lts/*"), engines("^26"), "lts"),
            (nvmrc("lts/*"), engines(">=28"), "lts"),
            (nvmrc("node"), engines("<=30"), "latest"),
        )
        for first, second, expected in cases:
            with self.subTest(first=first, second=second):
                result = resolve(second, first)
                self.assertEqual(result.request, expected)
                self.assertEqual(result.diagnostics[0].evidence, (first,))
                self.assertEqual(result.diagnostics[0].ignored, (second,))

    def test_equal_priority_conflicts_offer_choices(self) -> None:
        cases = (
            ((node_version("20"), nvmrc("22")), ("20", "22")),
            ((nvmrc("22.11.0"), runtime("^24")), ("22.11.0", "24")),
            ((nvmrc("20"), nvmrc("22", "app")), ("20", "22")),
            ((nvmrc("lts/*"), nvmrc("node", "app")), ("lts", "latest")),
            ((node_version("26.15.1"), nvmrc("lts/*")), ("26.15.1", "lts")),
            ((engines("^20", "a"), engines("^22", "b")), ("20", "22")),
        )
        for evidence, expected in cases:
            for observations in (evidence, evidence[::-1]):
                with self.subTest(evidence=observations):
                    result = resolve(*observations)
                    self.assertIsNone(result.request)
                    self.assertEqual(
                        result.choices,
                        tuple(VersionChoice(value, (item,)) for value, item in zip(expected, evidence, strict=True)),
                    )

    def test_unusable_declarations_warn_and_leave_the_rest(self) -> None:
        for value, kind in (("banana", "invalid"), ("lts/-1", "unsupported")):
            with self.subTest(value=value):
                result = resolve(nvmrc(value), engines("^22"))
                self.assertEqual(result.request, "22")
                self.assertIn(f"{kind} version declaration", result.diagnostics[0].message)

    def test_validates_only_emitted_request_forms(self) -> None:
        for value in ("latest", "lts", "22", "22.11", "22.11.0", "0"):
            self.assertTrue(validate_request(value), value)
        for value in ("", "v22", "022", "22.x", "^22", "lts/jod", "lts-jod", "node", "22.0.0-rc.1", "22\n", "22.1.2.3"):
            self.assertFalse(validate_request(value), value)


class NodeProjectTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def write(self, name: str, content: object) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if not isinstance(content, bytes):
            content = (content if isinstance(content, str) else json.dumps(content)).encode()
        path.write_bytes(content)

    def detect(self) -> DetectionResult:
        inventory = scan_inventory(self.root, lambda *_: False)
        assert inventory is not None
        return detect(inventory, BUILTIN_RULES)

    def versions(self) -> dict[str, str | None]:
        tools = self.detect().tools
        return {item.path[0]: item.value for tool in tools for item in tool.evidence if item.source is not None}

    def generate(self) -> tuple[Result, dict[str, str]]:
        result = CliRunner().invoke(app, [str(self.root)])
        self.assertEqual(result.exit_code, 0, result.output)
        return result, tomllib.loads((self.root / "mise.toml").read_text(encoding="utf-8"))["tools"]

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

    def test_package_json_is_opened_and_parsed_once(self) -> None:
        manifest = {"engines": {"node": ">=20"}, "devEngines": {"runtime": {"name": "node", "version": "^22"}}}
        self.write("package.json", b"\xef\xbb\xbf" + json.dumps(manifest).encode())
        with patch("repotainer.detection.readers.json.loads", wraps=json.loads) as parse:
            result = self.detect()
        parse.assert_called_once()
        path = Evidence(("package.json",))
        self.assertEqual(result, DetectionResult((ToolEvidence("node", (path, runtime("^22"), engines(">=20"))),), ()))

    def test_extracts_version_files(self) -> None:
        nvmrc_files = {
            "plain": ("v22.11.0\n", "v22.11.0"),
            "comments": ("\ufeff# team default\r\n\r\n  lts/jod # until 2027\r\n", "lts/jod"),
            "keys": ("engine = v8\n22\nother=1=2\n", "22"),
            "two": ("22\n20\n18\n", "22\n20"),
            "node-key": ("22\nnode=20\n", "node=20"),
            "repeated-key": ("a=1\na = 2\n22\n", "a = 2"),
        }
        for name, (content, _) in nvmrc_files.items():
            self.write(f"{name}/.nvmrc", content)
        for name, content in (("no-version", "a=1\n# 22\n"), ("blank", " \n")):
            self.write(f"{name}/.nvmrc", content)
        self.write("word/.node-version", "\n 22.11.0 ignored\n20\n")
        self.write("blank/.node-version", "\n")
        self.write("marked/.node-version", "\ufeffv22.11.0\r\n")
        self.write("marked-blank/.node-version", "\ufeff\r\n")
        expected = {name: value for name, (_, value) in nvmrc_files.items()}
        self.assertEqual(self.versions(), expected | {"word": "22.11.0", "marked": "v22.11.0"})

    def test_extracts_package_json_fields(self) -> None:
        node = {"name": "node", "version": "^22"}
        runtimes = {
            "object": (node, "^22"),
            "later-entry": ([{"name": "bun", "version": "1"}, node], "^22"),
            "alternatives": ([node, {"name": "node", "version": "^24"}], "^22 || ^24"),
            "any-version": ([node, {"name": "node"}], None),
            "other": ({"name": "deno", "version": "2"}, None),
            "unnamed": ({"version": "22"}, None),
            "number": ({"name": "node", "version": 22}, None),
            "text": ("node", None),
            "empty": ([], None),
        }
        for name, (value, _) in runtimes.items():
            self.write(f"{name}/package.json", {"devEngines": {"runtime": value}})
        for name, value in (
            ("engines-list", ["node"]),
            ("engines-number", {"node": 22}),
            ("engines-blank", {"node": ""}),
        ):
            self.write(f"{name}/package.json", {"engines": value})
        self.write("dev-engines-list/package.json", {"devEngines": [node]})
        self.assertEqual(self.versions(), {name: value for name, (_, value) in runtimes.items() if value})

    def test_generates_mise_requests(self) -> None:
        cases = (
            ({"package.json": {}}, "latest"),
            ({"package.json": "{"}, "latest"),
            ({"package.json": {"engines": {"node": ">=18"}}}, "lts"),
            ({"package.json": {"engines": {"node": ">=20"}}, ".nvmrc": "22.11.0\n"}, "22.11.0"),
            ({".node-version": "22\n"}, "22"),
        )
        for index, (files, expected) in enumerate(cases):
            with self.subTest(files=files):
                root = self.root
                self.root = root / str(index)
                for name, content in files.items():
                    self.write(name, content)
                _, tools = self.generate()
                self.assertEqual(tools, {"node": expected})
                self.root = root

    def test_reports_engines_set_aside_and_previews_an_existing_lts_request(self) -> None:
        self.write("package.json", {"engines": {"node": ">=22"}})
        self.write("old/.nvmrc", "20.11.0\n")
        result, tools = self.generate()
        self.assertEqual(tools, {"node": "20.11.0"})
        self.assertIn("Set aside: package.json 'engines.node' = '>=22'", result.stderr)
        self.write("mise.toml", '[tools]\nnode = "lts"\n')
        preview = CliRunner().invoke(app, ["--dry-run", str(self.root)])
        self.assertIn("Current Mise request: 'node' = \"lts\"", preview.stderr)

    def test_unattended_conflict_lists_candidates_and_exits(self) -> None:
        self.write(".nvmrc", "22\n")
        self.write(".node-version", "20\n")
        result = CliRunner().invoke(app, [str(self.root)])
        self.assertEqual(result.exit_code, 2, result.output)
        self.assertIn("Candidate: 20\n    .node-version = '20'", result.stderr)
        self.assertIn("Candidate: 22\n    .nvmrc = '22'", result.stderr)
        self.assertFalse((self.root / "mise.toml").exists())
