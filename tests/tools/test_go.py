import unittest

from repotainer.detection.model import Evidence, ToolEvidence
from repotainer.detection.rules.go import parse_go_line, parse_toolchain, parse_version_file, validate_request
from repotainer.version_resolution import VersionChoice, VersionResolution
from tests.support import ProjectTestCase, resolve_builtin


def go_line(value: str, *directory: str) -> Evidence:
    return Evidence((*directory, "go.mod"), ("go",), value, ("go", "module-go"))


def toolchain(value: str, *directory: str) -> Evidence:
    return Evidence((*directory, "go.mod"), ("toolchain",), value, ("go", "module-toolchain"))


def workspace(value: str) -> Evidence:
    return Evidence(("go.work",), ("go",), value, ("go", "workspace-go"))


def version_file(value: str, *directory: str) -> Evidence:
    return Evidence((*directory, ".go-version"), value=value, source=("go", "version-file"))


def resolve(*evidence: Evidence) -> VersionResolution:
    return resolve_builtin(ToolEvidence("go", evidence))


class GoVersionTests(unittest.TestCase):
    def test_selects_requests_without_diagnostics(self) -> None:
        cases = (
            ((go_line("1.24"),), "1.24"),
            ((go_line("1.24.3"),), "1.24.3"),
            ((go_line("1.24.0"), toolchain("go1.25.1")), "1.25.1"),
            # The go line counts when it is newer than the toolchain line
            ((go_line("1.25.2"), toolchain("go1.25.1")), "1.25.2"),
            # Versions are compared by number, and 1.24 comes before 1.24.0
            ((go_line("1.9", "a"), go_line("1.24.2", "b")), "1.24.2"),
            ((go_line("1.24", "a"), go_line("1.24.0", "b")), "1.24.0"),
            ((go_line("1.23.0", "a"), workspace("1.24.0")), "1.24.0"),
            ((version_file("1.24.3"),), "1.24.3"),
            ((version_file("v1.24"),), "1.24"),
            ((version_file("1"),), "1"),
            ((go_line("1.24"), version_file("1.25.1")), "1.25.1"),
            ((go_line("1.24"), version_file("1.24.0")), "1.24.0"),
            ((go_line("1.24.3"), version_file("1.24.3")), "1.24.3"),
            ((go_line("1.24.3"), version_file("1.24")), "1.24"),
            ((version_file("1.24", "a"), version_file("1.24.3", "b")), "1.24.3"),
        )
        for evidence, expected in cases:
            with self.subTest(evidence=evidence):
                self.assertEqual(resolve(*evidence), VersionResolution("go", expected))
                self.assertEqual(resolve(*reversed(evidence)), VersionResolution("go", expected))

    def test_minimums_set_aside_older_version_files(self) -> None:
        cases = (
            (go_line("1.24.0"), version_file("1.23.4"), "1.24.0"),
            (go_line("1.24.3"), version_file("1.24.2"), "1.24.3"),
            (go_line("1.24.0"), version_file("1.23"), "1.24.0"),
            (toolchain("go1.25.1"), version_file("1.24.3"), "1.25.1"),
        )
        for kept, ignored, expected in cases:
            with self.subTest(kept=kept, ignored=ignored):
                result = resolve(ignored, kept)
                self.assertEqual(result.request, expected)
                self.assertEqual([item.ignored for item in result.diagnostics], [(ignored,)])

    def test_conflicting_version_files_offer_both(self) -> None:
        pins = (version_file("1.23.4", "a"), version_file("1.24", "b"))
        result = resolve(*reversed(pins))
        self.assertIsNone(result.request)
        self.assertEqual(result.choices, (VersionChoice("1.23.4", pins[:1]), VersionChoice("1.24", pins[1:])))

    def test_unusable_versions_keep_their_kind(self) -> None:
        cases = (
            (
                parse_go_line,
                ("1.24rc1", "1.18beta2"),
                ("1", "0.9", "go1.24", "v1.24", "01.24", "1.24.x", "1.24 1.25", ""),
            ),
            (
                parse_toolchain,
                ("go1.24rc1", "go1.24.3-custom", "go1.24rc1-custom"),
                ("1.24.3", "go", "go1", "gogo1.24", "go1.24.3 extra", "local"),
            ),
            (
                parse_version_file,
                ("1.24rc1", "go1.24.3", "latest", "system"),
                (">=1.24", "1.24.x", "1.2.3.4", "vgo1.24", "01.24"),
            ),
        )
        for parse, unsupported, invalid in cases:
            for kind, values in (("unsupported", unsupported), ("invalid", invalid)):
                for value in values:
                    with self.subTest(parse=parse.__name__, value=value):
                        self.assertEqual(parse(value), kind)

    def test_unusable_declarations_leave_the_others(self) -> None:
        result = resolve(go_line("1.25rc1"), version_file("1.24.3"))
        self.assertEqual(result.request, "1.24.3")
        self.assertIn("unsupported version declaration", result.diagnostics[0].message)

    def test_validates_only_emitted_request_forms(self) -> None:
        for value in ("latest", "1", "1.24", "1.24.3"):
            self.assertTrue(validate_request(value), value)
        for value in ("", "go1.24", "v1.24", "01.24", "1.24rc1", "1.24.x", "1.24\n", "prefix:1.20"):
            self.assertFalse(validate_request(value), value)


class GoProjectTests(ProjectTestCase):
    def values(self) -> dict[tuple[str, ...], str]:
        """Map each declaration's directory and field to its value."""
        return {(item.path[0], *(item.field or ())): item.value for item in self.evidence("go") if item.value}

    def test_reads_top_level_lines(self) -> None:
        files = {
            "both": "module example.com/a\r\n\r\ngo 1.24.0 // minimum\r\n\r\ntoolchain\tgo1.25.1\r\n",
            "comments": "module a\n// go 1.20\n//go 1.21\ngo 1.24//note\n",
            "blocks": "module a\nrequire (\n\tgo 1.20\n\ttoolchain v1.0.0 // indirect\n) // end\ngo 1.24\n",
            "default": "go 1.24\ntoolchain default\n",
            "bom": "\ufeffgo 1.24\n",
            "repeated": "go 1.24\ngo 1.25\n",
            "extra": "go 1.24 1.25\n",
            "similar": "module go\ngodebug default=go1.21\ntoolchains go1.22\n",
            "absent": "module a\ngo\n",
        }
        for name, content in files.items():
            self.write(f"{name}/go.mod", content)
        self.write("work/go.work", "go 1.24.0\ntoolchain go1.24.2\nuse (\n\t./a\n\t./b\n)\n")
        self.assertEqual(
            self.values(),
            {
                ("both", "go"): "1.24.0",
                ("both", "toolchain"): "go1.25.1",
                ("comments", "go"): "1.24",
                ("blocks", "go"): "1.24",
                ("default", "go"): "1.24",
                ("bom", "go"): "1.24",
                ("repeated", "go"): "1.24\n1.25",
                ("extra", "go"): "1.24 1.25",
                ("work", "go"): "1.24.0",
                ("work", "toolchain"): "go1.24.2",
            },
        )
        # Every file establishes presence, including those without a version
        self.assertEqual({item.path[0] for item in self.evidence("go")}, {*files, "work"})

    def test_reads_version_files(self) -> None:
        files = {
            "plain": "1.24.3\n",
            "comment": "\ufeff# team version\n\n  v1.24  # note\n",
            "several": "1.24.3 1.23.4\n1.22\n",
            "blank": " \n# none\n",
        }
        for name, content in files.items():
            self.write(f"{name}/.go-version", content)
        self.assertEqual(self.values(), {("plain",): "1.24.3", ("comment",): "v1.24", ("several",): "1.24.3"})

    def test_generates_mise_requests(self) -> None:
        cases = (
            ({"go.mod": "module a\n"}, "latest"),
            ({"go.mod": "module a\n\ngo 1.24\n"}, "1.24"),
            ({"go.mod": "module a\n\ngo 1.24.0\n\ntoolchain go1.25.1\n"}, "1.25.1"),
            ({"go.work": "go 1.24.0\n\nuse ./a\n", "a/go.mod": "module a\n\ngo 1.23.0\n"}, "1.24.0"),
            ({"go.mod": "module a\n\ngo 1.24.0\n", ".go-version": "1.25.1\n"}, "1.25.1"),
            ({".go-version": "1.24\n"}, "1.24"),
        )
        for index, (files, expected) in enumerate(cases):
            with self.subTest(files=files):
                for name, content in files.items():
                    self.write(f"{index}/{name}", content)
                _, tools = self.generate(self.root / str(index))
                self.assertEqual(tools, {"go": expected})
