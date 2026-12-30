import json
import tempfile
import tomllib
import unittest
from pathlib import Path

from typer.testing import CliRunner

from repotainer.cli import app
from repotainer.detection import BUILTIN_REGISTRY, BUILTIN_RULES, detect
from repotainer.detection.model import Evidence, ToolEvidence
from repotainer.detection.rules.pnpm import validate_request
from repotainer.scanning.inventory import scan_inventory
from repotainer.version_resolution import VersionChoice, VersionResolution, resolve_tool


def dev_engines(value: str, *directory: str) -> Evidence:
    return Evidence((*directory, "package.json"), ("devEngines", "packageManager"), value, ("pnpm", "dev-engines"))


def package_manager(value: str, *directory: str) -> Evidence:
    return Evidence((*directory, "package.json"), ("packageManager",), value, ("pnpm", "package-manager"))


def engines(value: str, *directory: str) -> Evidence:
    return Evidence((*directory, "package.json"), ("engines", "pnpm"), value, ("pnpm", "engines"))


def resolve(*evidence: Evidence) -> VersionResolution:
    tool = BUILTIN_REGISTRY.get("pnpm")
    assert tool is not None and tool.installation is not None
    return resolve_tool(ToolEvidence("pnpm", evidence), tool.installation)


class PnpmVersionTests(unittest.TestCase):
    def test_selects_requests_without_diagnostics(self) -> None:
        cases = (
            ((package_manager("9.15.0"),), "9.15.0"),
            ((engines(">=9"),), "latest"),
            ((engines("*"),), "latest"),
            ((engines("^9.15.0"),), "9"),
            ((engines("^9 || ^10"),), "10"),
            ((engines("~10.4.1"),), "10.4"),
            ((engines("9.x"),), "9"),
            ((engines(">=9 <11"),), "10"),
            ((engines(">=9 <10.5"),), "10.4"),
            ((engines(">=9 <=10.5.2"),), "10.5.2"),
            # Upper bounds are followed without checking which releases exist
            ((engines(">=9 <40"),), "39"),
            ((dev_engines("^10"), package_manager("10.4.1"), engines(">=9")), "10.4.1"),
            ((dev_engines(">=10"), engines("<12")), "11"),
        )
        for evidence, expected in cases:
            with self.subTest(evidence=evidence):
                self.assertEqual(resolve(*evidence), VersionResolution("pnpm", expected))

    def test_conflicts_follow_source_priority(self) -> None:
        cases = (
            (dev_engines("^11"), package_manager("10.4.1"), "11"),
            (package_manager("9.15.0"), engines(">=10"), "9.15.0"),
        )
        for kept, ignored, expected in cases:
            with self.subTest(kept=kept):
                result = resolve(ignored, kept)
                self.assertEqual(result.request, expected)
                self.assertEqual([item.ignored for item in result.diagnostics], [(ignored,)])

    def test_conflicting_pins_offer_both(self) -> None:
        pins = (package_manager("9.15.0", "a"), package_manager("10.4.1", "b"))
        result = resolve(*pins)
        self.assertIsNone(result.request)
        self.assertEqual(result.choices, (VersionChoice("9.15.0", pins[:1]), VersionChoice("10.4.1", pins[1:])))

    def test_unusable_package_manager_versions_warn(self) -> None:
        cases = (
            ("9", "invalid"),
            ("^9.15.0", "invalid"),
            ("latest", "invalid"),
            ("09.1.0", "invalid"),
            ("12.0.0-rc.1", "unsupported"),
            ("https://registry.npmjs.org/pnpm/-/pnpm-9.15.0.tgz", "unsupported"),
        )
        for value, kind in cases:
            with self.subTest(value=value):
                result = resolve(package_manager(value))
                self.assertEqual(result.request, "latest")
                self.assertIn(f"{kind} version declaration", result.diagnostics[0].message)

    def test_validates_only_emitted_request_forms(self) -> None:
        for value in ("latest", "9", "9.15", "9.15.0"):
            self.assertTrue(validate_request(value), value)
        for value in ("", "lts", "v9", "09", "9.x", "^9", "9.15.0+sha512.a", "9\n", "9.1.2.3"):
            self.assertFalse(validate_request(value), value)


class PnpmProjectTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def write(self, name: str, content: object) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else json.dumps(content).encode())

    def evidence(self) -> tuple[Evidence, ...]:
        inventory = scan_inventory(self.root, lambda *_: False)
        assert inventory is not None
        result = detect(inventory, BUILTIN_RULES)
        self.assertEqual(result.diagnostics, ())
        return next((tool.evidence for tool in result.tools if tool.tool == "pnpm"), ())

    def test_pnpm_files_are_not_opened(self) -> None:
        for name in ("pnpm-lock.yaml", "pnpm-workspace.yaml"):
            self.write(name, b"\xff")
        self.assertEqual(self.evidence(), (Evidence(("pnpm-lock.yaml",)), Evidence(("pnpm-workspace.yaml",))))

    def test_extracts_package_json_fields(self) -> None:
        pnpm = {"name": "pnpm", "version": "^10"}
        manifests = {
            "pin": ({"packageManager": "pnpm@9.15.0"}, "9.15.0"),
            "hash": ({"packageManager": "pnpm@9.15.0+sha512.abc123"}, "9.15.0"),
            "object": ({"devEngines": {"packageManager": pnpm}}, "^10"),
            "list": ({"devEngines": {"packageManager": [{"name": "npm"}, pnpm]}}, "^10"),
            "engines": ({"engines": {"pnpm": ">=9"}}, ">=9"),
            # These name pnpm without a version
            "bare": ({"packageManager": "pnpm"}, None),
            "any-version": ({"devEngines": {"packageManager": {"name": "pnpm"}}}, None),
        }
        others = {
            "yarn": {"packageManager": "yarn@4.5.0"},
            "similar": {"packageManager": "pnpm-next@1.0.0"},
            "number": {"packageManager": 9},
            "npm": {"devEngines": {"packageManager": {"name": "npm", "version": "11"}}},
            "blank": {"engines": {"pnpm": " "}},
            "node": {"engines": {"node": ">=20"}},
        }
        for name, (manifest, _) in manifests.items():
            self.write(f"{name}/package.json", manifest)
        for name, manifest in others.items():
            self.write(f"{name}/package.json", manifest)
        found = {item.path[0]: item.value for item in self.evidence()}
        self.assertEqual(found, {name: value for name, (_, value) in manifests.items()})

    def test_generates_mise_requests(self) -> None:
        cases = (
            ({"package.json": {}, "pnpm-lock.yaml": b""}, {"node": "latest", "pnpm": "latest"}),
            ({"package.json": {}, "pnpm-workspace.yaml": b""}, {"node": "latest", "pnpm": "latest"}),
            (
                {"package.json": {"packageManager": "pnpm@9.15.0+sha512.abc", "engines": {"node": "^22"}}},
                {"node": "22", "pnpm": "9.15.0"},
            ),
            ({"package.json": {"packageManager": "yarn@4.5.0"}}, {"node": "latest"}),
        )
        for index, (files, expected) in enumerate(cases):
            with self.subTest(files=files):
                for name, content in files.items():
                    self.write(f"{index}/{name}", content)
                root = self.root / str(index)
                result = CliRunner().invoke(app, [str(root)])
                self.assertEqual(result.exit_code, 0, result.output)
                self.assertEqual(tomllib.loads((root / "mise.toml").read_text(encoding="utf-8"))["tools"], expected)
