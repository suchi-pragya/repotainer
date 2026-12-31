import unittest

from repotainer.detection.model import Evidence, ToolEvidence
from repotainer.detection.rules.bun import validate_request
from repotainer.version_resolution import VersionChoice, VersionResolution
from tests.support import ProjectTestCase, resolve_builtin


def runtime(value: str) -> Evidence:
    return Evidence(("package.json",), ("devEngines", "runtime"), value, ("bun", "runtime"))


def dev_engines(value: str) -> Evidence:
    return Evidence(("package.json",), ("devEngines", "packageManager"), value, ("bun", "dev-engines"))


def package_manager(value: str, *directory: str) -> Evidence:
    return Evidence((*directory, "package.json"), ("packageManager",), value, ("bun", "package-manager"))


def version_file(value: str, *directory: str) -> Evidence:
    return Evidence((*directory, ".bun-version"), value=value, source=("bun", "version-file"))


def engines(value: str) -> Evidence:
    return Evidence(("package.json",), ("engines", "bun"), value, ("bun", "engines"))


def resolve(*evidence: Evidence) -> VersionResolution:
    return resolve_builtin(ToolEvidence("bun", evidence))


class BunVersionTests(unittest.TestCase):
    def test_selects_requests_without_diagnostics(self) -> None:
        cases = (
            ((package_manager("1.2.3"),), "1.2.3"),
            ((package_manager("1.2"),), "1.2"),
            ((version_file("1.2.3"),), "1.2.3"),
            ((version_file("v1.2.3"),), "1.2.3"),
            ((version_file("bun-v1.2.3"),), "1.2.3"),
            ((version_file("1.2.x"),), "1.2"),
            ((version_file("1"),), "1"),
            ((version_file("latest"),), "latest"),
            ((version_file("latest"), engines("^1.2")), "1"),
            ((runtime("^1.2"),), "1"),
            ((dev_engines("~1.2.3"),), "1.2"),
            ((engines(">=1.1"),), "latest"),
            ((engines(">=1.1"), version_file("1.2.3")), "1.2.3"),
            ((runtime("^1.2"), package_manager("1.2.3"), version_file("1.2")), "1.2.3"),
        )
        for evidence, expected in cases:
            with self.subTest(evidence=evidence):
                self.assertEqual(resolve(*evidence), VersionResolution("bun", expected))

    def test_conflicts_follow_source_priority(self) -> None:
        cases = (
            (runtime("1.2.3"), dev_engines("1.3.0"), "1.2.3"),
            (dev_engines("1.3.0"), package_manager("1.1.5"), "1.3.0"),
            (package_manager("1.1.5"), version_file("1.2.3"), "1.1.5"),
            (version_file("1.2.3"), engines(">=1.3"), "1.2.3"),
        )
        for kept, ignored, expected in cases:
            with self.subTest(kept=kept):
                result = resolve(ignored, kept)
                self.assertEqual(result.request, expected)
                self.assertEqual([item.ignored for item in result.diagnostics], [(ignored,)])

    def test_conflicting_pins_offer_both(self) -> None:
        pins = (version_file("1.1.5", "a"), version_file("1.2.3", "b"))
        result = resolve(*pins)
        self.assertIsNone(result.request)
        self.assertEqual(result.choices, (VersionChoice("1.1.5", pins[:1]), VersionChoice("1.2.3", pins[1:])))

    def test_unusable_declarations_warn_and_leave_the_rest(self) -> None:
        cases = (
            (version_file("canary"), "unsupported"),
            (version_file("1.3.0-canary.1"), "unsupported"),
            (package_manager("https://example.com/bun.tgz"), "unsupported"),
            (package_manager("newest"), "invalid"),
            (version_file("bun-1.2.3"), "invalid"),
        )
        for evidence, kind in cases:
            with self.subTest(evidence=evidence):
                result = resolve(evidence)
                self.assertEqual(result.request, "latest")
                self.assertIn(f"{kind} version declaration", result.diagnostics[0].message)
                self.assertEqual(resolve(evidence, engines("1.2.3")).request, "1.2.3")

    def test_validates_only_emitted_request_forms(self) -> None:
        for value in ("latest", "1", "1.2", "1.2.3"):
            self.assertTrue(validate_request(value), value)
        for value in ("", "canary", "v1", "bun-v1.2.3", "^1", "1.2.3+sha224.a", "1\n"):
            self.assertFalse(validate_request(value), value)


class BunProjectTests(ProjectTestCase):
    def test_project_files_establish_presence_without_being_read(self) -> None:
        for name in ("bun.lock", "bun.lockb", "bunfig.toml"):
            self.write(f"{name}-project/{name}", b"\xff")
        found = {item.path[1]: item.value for item in self.evidence("bun")}
        self.assertEqual(found, {"bun.lock": None, "bun.lockb": None, "bunfig.toml": None})
        self.assertEqual(self.detect().diagnostics, ())

    def test_extracts_version_files(self) -> None:
        cases = {
            "plain": ("1.2.3\n", "1.2.3"),
            "windows": ("\ufeff1.2.3\r\n", "1.2.3"),
            "comment": ("# pinned\n\n1.2.3 # for CI\n", "1.2.3"),
            "range": (">= 1.2\n", ">= 1.2"),
        }
        for name, (content, _) in cases.items():
            self.write(f"{name}/.bun-version", content)
        self.write("blank/.bun-version", "\n# nothing\n")
        found = {item.path[0]: item.value for item in self.evidence("bun")}
        self.assertEqual(found, {name: value for name, (_, value) in cases.items()})

    def test_extracts_package_json_fields(self) -> None:
        bun = {"name": "bun", "version": "^1.2"}
        manifests = {
            "pin": ({"packageManager": "bun@1.2.3"}, "1.2.3"),
            "hash": ({"packageManager": "bun@1.2.3+sha224.953c"}, "1.2.3"),
            "runtime": ({"devEngines": {"runtime": [{"name": "node", "version": "22"}, bun]}}, "^1.2"),
            "manager": ({"devEngines": {"packageManager": bun}}, "^1.2"),
            "engines": ({"engines": {"bun": ">=1.1"}}, ">=1.1"),
            "bare": ({"packageManager": "bun"}, None),
            "any": ({"devEngines": {"runtime": {"name": "bun"}}}, None),
        }
        for name, (manifest, _) in manifests.items():
            self.write(f"{name}/package.json", manifest)
        # A dependency on Bun's types or another package manager does not mean that the project uses Bun.
        self.write("types/package.json", {"devDependencies": {"@types/bun": "1.2.3"}})
        self.write("pnpm/package.json", {"packageManager": "pnpm@9.15.0", "engines": {"node": ">=20"}})
        found = {item.path[0]: item.value for item in self.evidence("bun")}
        self.assertEqual(found, {name: value for name, (_, value) in manifests.items()})

    def test_generates_mise_requests(self) -> None:
        cases = (
            ({"package.json": {}, "bun.lock": "{}"}, {"node": "latest", "bun": "latest"}),
            ({"bunfig.toml": "", ".bun-version": "1.2.3\n"}, {"bun": "1.2.3"}),
            (
                {"package.json": {"packageManager": "bun@1.2.3", "engines": {"node": "^22", "bun": ">=1.1"}}},
                {"node": "22", "bun": "1.2.3"},
            ),
            (
                {"package.json": {"devEngines": {"runtime": {"name": "bun", "version": "1.2.3"}}}},
                {"node": "latest", "bun": "1.2.3"},
            ),
        )
        for index, (files, expected) in enumerate(cases):
            with self.subTest(files=files):
                for name, content in files.items():
                    self.write(f"{index}/{name}", content)
                _, tools = self.generate(self.root / str(index))
                self.assertEqual(tools, expected)
