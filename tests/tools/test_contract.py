"""Rules that every registered tool follows. New tools are covered as soon as they are registered."""

import tomllib
from importlib.util import find_spec

from repotainer.detection import BUILTIN_REGISTRY, BUILTIN_RULES, detect
from repotainer.detection.model import LATEST, Evidence, ParseFailure, ToolEvidence
from tests.support import CliTestCase, resolve_builtin

TOOLS = tuple(BUILTIN_REGISTRY._tools.values())
INSTALLABLE = tuple((tool, tool.installation) for tool in TOOLS if tool.installation is not None)
SOURCES = tuple((tool, source) for tool, policy in INSTALLABLE for tier in policy.tiers for source in tier)

# Some files can have any name, so their rules match the extension.
EXAMPLE_FILES = {
    ".gradle": "build.gradle",
    ".kts": "build.gradle.kts",
    ".csproj": "App.csproj",
    ".fsproj": "App.fsproj",
    ".vbproj": "App.vbproj",
}


class ToolContractTests(CliTestCase):
    def test_every_tool_has_its_own_test_file(self) -> None:
        for tool in TOOLS:
            with self.subTest(tool=tool.id):
                module = f"test_{tool.id.replace('-', '_')}"
                self.assertIsNotNone(find_spec(f"tests.tools.{module}"), f"add tests/tools/{module}.py")

    def test_requests_are_limited_to_safe_values(self) -> None:
        for tool, policy in INSTALLABLE:
            self.assertTrue(policy.validate_request(LATEST), tool.id)
            for value in (
                "",
                " ",
                "banana",
                "latest\n",
                " latest",
                "1.2.3\n",
                '1"',
                "1\x1b",
                "1 2",
                ">=1",
                "1.2.3.4.5",
            ):
                with self.subTest(tool=tool.id, value=value):
                    self.assertFalse(policy.validate_request(value))

    def test_unreadable_declarations_warn_and_request_latest(self) -> None:
        for tool, source in SOURCES:
            for value in ("not a version", "\x1b", "1" * 5000):
                with self.subTest(tool=tool.id, source=source.id, value=value[:20]):
                    self.assertIsInstance(source.parse(value), ParseFailure)
                    evidence = Evidence(("file",), value=value, source=(tool.id, source.id))
                    result = resolve_builtin(ToolEvidence(tool.id, (evidence,)))
                    self.assertEqual(result.request, LATEST)
                    self.assertEqual(result.diagnostics[0].evidence, (evidence,))

    def test_damaged_and_empty_files_declare_no_version(self) -> None:
        for tool, source in SOURCES:
            filename = source.selector.filename or EXAMPLE_FILES.get(source.selector.extension)
            assert filename is not None, "give this source an example path here"
            for name, content in (("damaged", b"\xff"), ("empty", b"")):
                with self.subTest(tool=tool.id, source=source.id, content=name):
                    self.write(f"{name}/{filename}", content)
                    values = [item.value for item in self.evidence(tool.id)]
                    self.assertEqual(values, [None] * len(values))

    def test_presence_alone_requests_every_installable_tool(self) -> None:
        """Files named by the rules, with minimal valid contents, reach `mise.toml` as valid requests."""
        contents = {"package.json": "{}", "pyproject.toml": "[tool.poetry]\n"}
        for rule in BUILTIN_RULES:
            for selector in rule.selectors:
                filename = selector.filename or EXAMPLE_FILES.get(selector.extension)
                assert filename is not None, "give this rule an example path here"
                self.write(filename, contents.get(filename, ""))
        found = {tool.tool for tool in detect(self.inventory(), BUILTIN_RULES).tools}
        self.assertEqual(found, {tool.id for tool in TOOLS})
        preview = self._preview_files(self._invoke_dry_run(self.root))
        _, tools = self.generate()
        self.assertEqual(tools, {tool.id: LATEST for tool, _ in INSTALLABLE})
        proposed = next(content for path, (_, content) in preview.items() if path.name == "mise.toml")
        self.assertEqual(tomllib.loads(proposed.decode())["tools"], tools)
