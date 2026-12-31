import unittest

from repotainer.detection.model import Evidence, ToolEvidence
from repotainer.detection.rules.rust import parse_channel, parse_rust_version, validate_request
from repotainer.version_resolution import VersionChoice, VersionResolution
from tests.support import ProjectTestCase, resolve_builtin


def channel(value: str, *directory: str) -> Evidence:
    return Evidence((*directory, "rust-toolchain.toml"), ("toolchain", "channel"), value, ("rust", "toolchain-channel"))


def package(value: str, *directory: str) -> Evidence:
    return Evidence((*directory, "Cargo.toml"), ("package", "rust-version"), value, ("rust", "package-rust-version"))


def workspace(value: str) -> Evidence:
    return Evidence(
        ("Cargo.toml",), ("workspace", "package", "rust-version"), value, ("rust", "workspace-rust-version")
    )


def resolve(*evidence: Evidence) -> VersionResolution:
    return resolve_builtin(ToolEvidence("rust", evidence))


class RustVersionTests(unittest.TestCase):
    def test_selects_requests_without_diagnostics(self) -> None:
        cases = (
            ((package("1.85"),), "1.85"),
            ((package("1.85.1"),), "1.85.1"),
            ((package("1"),), "1"),
            # Versions are compared by number
            ((package("1.9", "a"), package("1.85", "b")), "1.85"),
            ((package("1.80", "a"), workspace("1.85")), "1.85"),
            ((channel("1.90.0"),), "1.90.0"),
            ((channel("1.90"),), "1.90"),
            ((channel("1.90.0"), package("1.85")), "1.90.0"),
            ((channel("1.85"), package("1.85.1")), "1.85"),
            ((channel("1.90", "a"), channel("1.90.0", "b")), "1.90.0"),
            ((channel("stable"), package("1.85")), "stable"),
            ((channel("beta"), workspace("1.85")), "beta"),
            ((channel("nightly", "a"), channel("nightly", "b")), "nightly"),
            ((channel("nightly-2026-12-01"), package("1.85")), "nightly-2026-12-01"),
        )
        for evidence, expected in cases:
            with self.subTest(evidence=evidence):
                self.assertEqual(resolve(*evidence), VersionResolution("rust", expected))
                self.assertEqual(resolve(*reversed(evidence)), VersionResolution("rust", expected))

    def test_toolchain_file_sets_aside_newer_minimums(self) -> None:
        for kept, ignored in (
            (channel("1.80.0"), package("1.85")),
            (channel("1.80"), workspace("1.85")),
            (channel("1.85.0"), package("1.85.1")),
        ):
            with self.subTest(kept=kept, ignored=ignored):
                result = resolve(ignored, kept)
                self.assertEqual(result.request, kept.value)
                self.assertEqual([item.ignored for item in result.diagnostics], [(ignored,)])

    def test_conflicting_toolchain_files_offer_both(self) -> None:
        for first, second in (
            ("1.80.0", "1.90"),
            ("nightly", "stable"),
            ("1.90.0", "stable"),
            ("nightly", "nightly-2026-12-01"),
        ):
            with self.subTest(first=first, second=second):
                files = (channel(first, "a"), channel(second, "b"))
                result = resolve(*reversed(files))
                self.assertIsNone(result.request)
                self.assertEqual(result.choices, (VersionChoice(first, files[:1]), VersionChoice(second, files[1:])))

    def test_unusable_versions_keep_their_kind(self) -> None:
        cases = (
            (
                parse_channel,
                (
                    "stable-2026-12-10",
                    "beta-2026-12-01",
                    "1.90-beta",
                    "1.90.0-beta.2",
                    "stable-x86_64-unknown-linux-gnu",
                    "nightly-2026-12-01-aarch64-apple-darwin",
                    "1.90.0-x86_64-pc-windows-msvc",
                ),
                ("1", "v1.90", "01.90", "1.90.x", ">=1.90", "Stable", "my-toolchain", "nightly-2026-1-1", "latest"),
            ),
            (
                parse_rust_version,
                (),
                (">=1.85", "^1.85", "1.85.0-nightly", "1.85.x", "v1.85", "01.85", "1.2.3.4", "stable", " 1.85"),
            ),
        )
        for parse, unsupported, invalid in cases:
            for kind, values in (("unsupported", unsupported), ("invalid", invalid)):
                for value in values:
                    with self.subTest(parse=parse.__name__, value=value):
                        self.assertEqual(parse(value), kind)

    def test_unusable_declarations_leave_the_others(self) -> None:
        result = resolve(channel("stable-x86_64-unknown-linux-gnu"), package("1.85"))
        self.assertEqual(result.request, "1.85")
        self.assertIn("unsupported version declaration", result.diagnostics[0].message)

    def test_validates_only_emitted_request_forms(self) -> None:
        for value in ("latest", "1", "1.85", "1.85.1", "stable", "beta", "nightly", "nightly-2026-12-01"):
            self.assertTrue(validate_request(value), value)
        for value in ("", "v1.85", "01.85", "1.85.x", "1.85\n", "nightly\n", "beta-2026-12-01", "stable-msvc"):
            self.assertFalse(validate_request(value), value)


class RustProjectTests(ProjectTestCase):
    def test_reads_declarations(self) -> None:
        files = {
            "package/Cargo.toml": '[package]\nname = "a"\nrust-version = "1.85" # minimum\n',
            "workspace/Cargo.toml": '[workspace.package]\nrust-version = "1.86"\n',
            "both/Cargo.toml": '[package]\nrust-version = "1.80"\n[workspace.package]\nrust-version = "1.81"\n',
            "inherits/Cargo.toml": "[package]\nrust-version.workspace = true\n",
            "number/Cargo.toml": "[package]\nrust-version = 1.85\n",
            "blank/Cargo.toml": '[package]\nrust-version = " "\n',
            "elsewhere/Cargo.toml": 'rust-version = "1.85"\n[dependencies]\nrust-version = "1.85"\n',
            "channel/rust-toolchain.toml": '\ufeff[toolchain]\nchannel = "nightly"\ncomponents = ["rust-src"]\n',
            "path/rust-toolchain.toml": '[toolchain]\npath = "/opt/rust"\n',
        }
        for name, content in files.items():
            self.write(name, content)
        evidence = self.evidence("rust")
        self.assertEqual(
            {("/".join(item.path), ".".join(item.field or ())): item.value for item in evidence if item.value},
            {
                ("package/Cargo.toml", "package.rust-version"): "1.85",
                ("workspace/Cargo.toml", "workspace.package.rust-version"): "1.86",
                ("both/Cargo.toml", "package.rust-version"): "1.80",
                ("both/Cargo.toml", "workspace.package.rust-version"): "1.81",
                ("channel/rust-toolchain.toml", "toolchain.channel"): "nightly",
            },
        )
        # Every file establishes presence, including those without a version
        self.assertEqual({"/".join(item.path) for item in evidence}, set(files))

    def test_generates_mise_requests(self) -> None:
        manifest = '[package]\nname = "a"\n'
        cases = (
            ({"Cargo.toml": manifest}, "latest"),
            ({"Cargo.toml": f'{manifest}rust-version = "1.85"\n'}, "1.85"),
            ({"Cargo.toml": manifest, "rust-toolchain.toml": '[toolchain]\nchannel = "stable"\n'}, "stable"),
            (
                {
                    "Cargo.toml": '[workspace]\nmembers = ["a"]\n[workspace.package]\nrust-version = "1.85"\n',
                    "a/Cargo.toml": f"{manifest}rust-version.workspace = true\n",
                },
                "1.85",
            ),
            (
                {
                    "Cargo.toml": f'{manifest}rust-version = "1.85"\n',
                    "rust-toolchain.toml": '[toolchain]\nchannel = "nightly-2026-12-01"\n',
                },
                "nightly-2026-12-01",
            ),
        )
        for index, (files, expected) in enumerate(cases):
            with self.subTest(files=files):
                for name, content in files.items():
                    self.write(f"{index}/{name}", content)
                _, tools = self.generate(self.root / str(index))
                self.assertEqual(tools, {"rust": expected})
