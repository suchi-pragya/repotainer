import unittest

from repotainer.detection.model import Evidence, ToolEvidence
from repotainer.detection.rules.gradle import parse_distribution, parse_release, validate_request
from repotainer.version_resolution import VersionChoice, VersionResolution
from tests.support import ProjectTestCase, resolve_builtin

DOWNLOADS = "https\\://services.gradle.org/distributions"


def wrapper(value: str, *directory: str) -> Evidence:
    path = (*directory, "gradle", "wrapper", "gradle-wrapper.properties")
    return Evidence(path, ("distributionUrl",), f"gradle-{value}-bin.zip", ("gradle", "wrapper"))


def sdkman(value: str) -> Evidence:
    return Evidence((".sdkmanrc",), ("gradle",), value, ("gradle", "sdkmanrc"))


def resolve(*evidence: Evidence) -> VersionResolution:
    return resolve_builtin(ToolEvidence("gradle", evidence))


class GradleVersionTests(unittest.TestCase):
    def test_requests_the_declared_release(self) -> None:
        for evidence, expected in (
            ((wrapper("8.10.2"),), "8.10.2"),
            # A first release is named 8.10, which Mise would read as the newest 8.10 patch
            ((wrapper("8.10"),), "8.10.0"),
            ((sdkman("7.6"),), "7.6.0"),
            ((wrapper("8.10", "a"), wrapper("8.10", "b"), sdkman("8.10")), "8.10.0"),
        ):
            with self.subTest(evidence=evidence):
                self.assertEqual(resolve(*evidence), VersionResolution("gradle", expected))

    def test_wrapper_sets_aside_sdkmanrc(self) -> None:
        result = resolve(sdkman("8.10"), wrapper("9.0.0"))
        self.assertEqual(result.request, "9.0.0")
        self.assertEqual(result.diagnostics[0].ignored, (sdkman("8.10"),))

    def test_conflicting_wrappers_offer_both(self) -> None:
        files = (wrapper("8.10", "a"), wrapper("9.0.0", "b"))
        result = resolve(*reversed(files))
        self.assertIsNone(result.request)
        self.assertEqual(result.choices, (VersionChoice("8.10.0", files[:1]), VersionChoice("9.0.0", files[1:])))

    def test_unusable_versions_keep_their_kind(self) -> None:
        self.assertEqual(parse_distribution("gradle-8.10-all.zip"), "8.10.0")
        for value in ("gradle-9.0.0-rc-1-bin.zip", "gradle-8.10-src.zip", "gradle-8-bin.zip", "company-gradle.zip"):
            with self.subTest(value=value):
                self.assertEqual(parse_distribution(value), "unsupported")
        for value in ("9.0.0-rc-1", "8.0-milestone-1", "9.1.0-20250801002108+0000"):
            with self.subTest(value=value):
                self.assertEqual(parse_release(value), "unsupported")
        for value in ("8", "v8.10", "08.10", "8.10.0.1", "latest", ">=8.10"):
            with self.subTest(value=value):
                self.assertEqual(parse_release(value), "invalid")

    def test_validates_only_emitted_request_forms(self) -> None:
        for value in ("latest", "8.10.0", "9.0.0"):
            self.assertTrue(validate_request(value), value)
        for value in ("", "8", "8.10", "8.10.0\n", "gradle-8.10.0", "9.0.0-rc-1"):
            self.assertFalse(validate_request(value), value)


class GradleProjectTests(ProjectTestCase):
    def test_reads_the_wrapper_without_its_url(self) -> None:
        url = "distributionUrl=https\\://user\\:secret@example.com/gradle-8.10.2-all.zip?token=secret\r\n"
        self.write("gradle/wrapper/gradle-wrapper.properties", f"distributionBase=GRADLE_USER_HOME\r\n{url}")
        self.assertEqual([item.value for item in self.evidence("gradle")], ["gradle-8.10.2-all.zip"])
        self.assertNotIn("secret", str(self.detect()))

    def test_generates_mise_requests(self) -> None:
        latest = {"java": "latest", "gradle": "latest"}
        wrapper_file = {
            "gradle/wrapper/gradle-wrapper.properties": f"distributionUrl={DOWNLOADS}/gradle-8.10-bin.zip\n"
        }
        toolchain = "java {\n    toolchain {\n        languageVersion = JavaLanguageVersion.of(17)\n    }\n}\n"
        convention = "buildSrc/src/main/kotlin/conventions.gradle.kts"
        cases = (
            ({"build.gradle": ""}, latest),
            ({"settings.gradle.kts": ""}, latest),
            ({"other.gradle": "", "build.kts": toolchain}, {}),
            (wrapper_file, {"java": "latest", "gradle": "8.10.0"}),
            ({"build.gradle": toolchain, **wrapper_file}, {"java": "17", "gradle": "8.10.0"}),
            ({"settings.gradle.kts": "", convention: toolchain}, {"java": "17", "gradle": "latest"}),
            ({".sdkmanrc": "gradle=8.10\njava=21.0.5-tem\n"}, {"java": "temurin-21.0.5", "gradle": "8.10.0"}),
        )
        for index, (files, expected) in enumerate(cases):
            with self.subTest(files=files):
                for name, content in files.items():
                    self.write(f"{index}/{name}", content)
                _, tools = self.generate(self.root / str(index))
                self.assertEqual(tools, expected)
