import unittest

from repotainer.detection.model import Evidence, ToolEvidence
from repotainer.detection.rules.dotnet import parse_frameworks, parse_sdk_version, validate_request
from repotainer.version_resolution import VersionChoice, VersionResolution
from tests.support import ProjectTestCase, resolve_builtin


def sdk(value: str, *directory: str) -> Evidence:
    return Evidence((*directory, "global.json"), ("sdk", "version"), value, ("dotnet", "global-json"))


def target(value: str, name: str = "App") -> Evidence:
    return Evidence((f"{name}.csproj",), ("TargetFramework",), value, ("dotnet", ".csproj-frameworks"))


def resolve(*evidence: Evidence) -> VersionResolution:
    return resolve_builtin(ToolEvidence("dotnet", evidence))


def project(content: str = "", sdk: str = ' Sdk="Microsoft.NET.Sdk"') -> str:
    return f"<Project{sdk}>\n<PropertyGroup>{content}</PropertyGroup>\n</Project>\n"


def framework(value: str) -> str:
    return project(f"<TargetFramework>{value}</TargetFramework>")


class DotnetVersionTests(unittest.TestCase):
    def test_requests_the_declared_version(self) -> None:
        for evidence, expected in (
            ((sdk("8.0.419"),), "8.0.419"),
            ((sdk("8.0.419, rollForward disable"),), "8.0.419"),
            ((sdk("8.0.419, rollForward latestPatch"),), "8.0.419"),
            ((sdk("8.0.419, rollForward major"),), "8.0.419"),
            ((sdk("8.0.419, rollForward latestFeature"),), "8.0"),
            ((sdk("8.0.419, rollForward latestMajor"),), "8.0"),
            ((sdk("8.0.0, rollForward feature"),), "8.0"),
            ((sdk("2.1.4"),), "2.1.4"),
            ((sdk("11.0.100-rc.1.26425.128, rollForward latestMinor"),), "11.0.100-rc.1.26425.128"),
            ((target("net8.0"),), "8.0"),
            ((target("net6.0", "a"), target("net9.0;netstandard2.0", "b")), "9.0"),
            ((sdk("10.0.401"), target("net8.0")), "10.0.401"),
            ((sdk("8.0.401", "a"), sdk("8.0.419", "b")), "8.0.419"),
            # Only an exact version keeps the request inside the 8.0.4xx band
            ((sdk("8.0.401", "a"), sdk("8.0.419, rollForward latestFeature", "b")), "8.0.419"),
            ((sdk("8.0.419, rollForward latestMajor"), target("net9.0")), "9.0"),
        ):
            with self.subTest(evidence=evidence):
                self.assertEqual(resolve(*evidence), VersionResolution("dotnet", expected))

    def test_global_json_sets_aside_a_newer_framework(self) -> None:
        result = resolve(target("net9.0"), sdk("8.0.419"))
        self.assertEqual(result.request, "8.0.419")
        self.assertEqual(result.diagnostics[0].ignored, (target("net9.0"),))

    def test_conflicting_global_json_files_offer_both(self) -> None:
        for first, second in (("8.0.419", "9.0.100"), ("11.0.100-rc.1.1", "11.0.100-rc.2.1")):
            with self.subTest(first=first):
                files = (sdk(first, "a"), sdk(second, "b"))
                result = resolve(*reversed(files))
                self.assertIsNone(result.request)
                self.assertEqual(result.choices, (VersionChoice(first, files[:1]), VersionChoice(second, files[1:])))

    def test_reads_framework_names(self) -> None:
        for value, expected in (
            ("net8.0-windows10.0.18362.0", (8, 0, 0)),
            ("net10.0-android", (10, 0, 0)),
            ("net8;net462", (8, 0, 0)),
            ("netcoreapp3.1", (3, 1, 0)),
            ("$(Extra);NET6.0", (6, 0, 0)),
        ):
            with self.subTest(value=value):
                parsed = parse_frameworks(value)
                self.assertEqual(getattr(parsed, "minimum", parsed), expected)

    def test_unusable_versions_keep_their_kind(self) -> None:
        for value in ("$(DefaultFramework)", "netstandard2.0;$(Extra)"):
            self.assertEqual(parse_frameworks(value), "unsupported", value)
        for value in ("banana", "net8.0.1", "net8.x"):
            self.assertEqual(parse_frameworks(value), "invalid", value)
        for value in ("8.0.0", "8.0.11, rollForward disable"):
            self.assertEqual(parse_sdk_version(value), "unsupported", value)
        for value in ("8", "8.0", "8.0.x", "08.0.100", "v8.0.100", "8.0.100, rollForward sideways", "latest"):
            self.assertEqual(parse_sdk_version(value), "invalid", value)

    def test_validates_only_emitted_request_forms(self) -> None:
        for value in ("latest", "8.0", "8.0.419", "11.0.100-rc.1.26425.128"):
            self.assertTrue(validate_request(value), value)
        for value in ("", "8", "8.0\n", "8.0.x", "8.0.419-", "8.0.419, rollForward major", "net8.0", "lts"):
            self.assertFalse(validate_request(value), value)


class DotnetProjectTests(ProjectTestCase):
    def values(self, content: str, name: str = "App.csproj") -> list[str]:
        self.write(name, content)
        return [item.value for item in self.evidence("dotnet") if item.value is not None]

    def test_reads_frameworks_set_in_the_file(self) -> None:
        plain = "<TargetFramework>net8.0</TargetFramework>"
        for content, expected in (
            (project(plain), ["net8.0"]),
            (project("<TargetFrameworks> net8.0 ;\n net9.0; </TargetFrameworks>"), ["net8.0;net9.0"]),
            (project("<Tfm>net8.0</Tfm><TargetFramework>$(tfm)</TargetFramework>"), ["net8.0"]),
            (project("<TargetFramework>$(Tfm)</TargetFramework>"), ["$(Tfm)"]),
            (project(plain + "<TargetFrameworks>$(TargetFrameworks);net9.0</TargetFrameworks>"), ["net8.0;net9.0"]),
            (project("<A>$(B)</A><B>$(A)</B><TargetFramework>$(A)</TargetFramework>"), []),
            (project(f"<!-- {plain} -->"), []),
            (project("<TargetFramework Condition=\"'$(X)' == ''\">net8.0</TargetFramework>"), []),
            (project(plain).replace("<PropertyGroup>", '<PropertyGroup Condition="false">'), []),
            (framework("netstandard2.0"), []),
            (framework("net10.0"), ["net10.0"]),
            (project("<TargetFrameworks>net48;net4.8;net10;net40-client;netstandard2.0</TargetFrameworks>"), []),
            (project(plain, ' Sdk="X" xmlns="http://schemas.microsoft.com/developer/msbuild/2003"'), ["net8.0"]),
        ):
            with self.subTest(content=content):
                self.assertEqual(self.values(content), expected)

    def test_older_projects_and_other_global_json_files_are_not_dotnet(self) -> None:
        old = project("<TargetFrameworkVersion>v4.8</TargetFrameworkVersion>", ' ToolsVersion="15.0"')
        self.write("Old.csproj", old)
        self.write("locales/global.json", {"sdk": "Software kit", "title": "Hello"})
        self.write("native.sln", "")
        self.assertEqual(self.evidence("dotnet"), ())

    def test_global_json_can_contain_comments(self) -> None:
        text = '{ // https://aka.ms/x\n "sdk": { /* "version": "7.0.100", */ "version": "8.0.419" },\n "u": "a//b" }'
        self.assertEqual(self.values(text, "global.json"), ["8.0.419"])
        self.assertEqual(self.detect().diagnostics, ())

    def test_generates_mise_requests(self) -> None:
        import_sdk = '<Project><Import Project="Sdk.props" Sdk="Microsoft.NET.Sdk" /></Project>'
        cases: tuple[tuple[dict[str, object], dict[str, str]], ...] = (
            ({"App.csproj": framework("netstandard2.0")}, {"dotnet": "latest"}),
            ({"App.csproj": import_sdk}, {"dotnet": "latest"}),
            ({"App.csproj": '<Project><Sdk Name="X" /></Project>'}, {"dotnet": "latest"}),
            ({"App.fsproj": framework("net9.0")}, {"dotnet": "9.0"}),
            ({"App.vbproj": framework("net8.0-windows")}, {"dotnet": "8.0"}),
            (
                {
                    "Directory.Build.props": project(sdk="").replace(
                        "><", "><TargetFramework>net8.0</TargetFramework><"
                    ),
                    "src/App.csproj": project(),
                },
                {"dotnet": "8.0"},
            ),
            ({"global.json": {"msbuild-sdks": {"X": "1.0.0"}}}, {"dotnet": "latest"}),
            ({"global.json": {"test": {"runner": "X"}}}, {}),
            (
                {
                    "global.json": {"sdk": {"version": "10.0.401", "rollForward": "latestFeature"}},
                    "App.csproj": framework("net8.0"),
                },
                {"dotnet": "10.0"},
            ),
        )
        for index, (files, expected) in enumerate(cases):
            with self.subTest(files=files):
                for name, content in files.items():
                    self.write(f"{index}/{name}", content)
                _, tools = self.generate(self.root / str(index))
                self.assertEqual(tools, expected)
