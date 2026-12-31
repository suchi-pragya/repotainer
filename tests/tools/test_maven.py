import unittest

from repotainer.detection.model import Evidence, ToolEvidence
from repotainer.detection.rules.maven import parse_distribution, parse_release, validate_request
from repotainer.version_resolution import VersionChoice, VersionResolution
from tests.support import ProjectTestCase, resolve_builtin

CENTRAL = "https://repo.maven.apache.org/maven2/org/apache/maven/apache-maven"


def wrapper(value: str, *directory: str) -> Evidence:
    path = (*directory, ".mvn", "wrapper", "maven-wrapper.properties")
    return Evidence(path, ("distributionUrl",), f"apache-maven-{value}-bin.zip", ("maven", "wrapper"))


def sdkman(value: str) -> Evidence:
    return Evidence((".sdkmanrc",), ("maven",), value, ("maven", "sdkmanrc"))


def resolve(*evidence: Evidence) -> VersionResolution:
    return resolve_builtin(ToolEvidence("maven", evidence))


class MavenVersionTests(unittest.TestCase):
    def test_requests_the_declared_release(self) -> None:
        for evidence, expected in (
            ((wrapper("3.9.9"),), "3.9.9"),
            ((sdkman("3.8.8"),), "3.8.8"),
            ((wrapper("4.0.0-rc-5"),), "4.0.0-rc-5"),
            ((wrapper("3.9.9", "a"), wrapper("3.9.9", "b"), sdkman("3.9.9")), "3.9.9"),
        ):
            with self.subTest(evidence=evidence):
                self.assertEqual(resolve(*evidence), VersionResolution("maven", expected))

    def test_wrapper_sets_aside_sdkmanrc(self) -> None:
        result = resolve(sdkman("3.8.8"), wrapper("3.9.9"))
        self.assertEqual(result.request, "3.9.9")
        self.assertEqual(result.diagnostics[0].ignored, (sdkman("3.8.8"),))

    def test_conflicting_wrappers_offer_both(self) -> None:
        files = (wrapper("3.8.8", "a"), wrapper("3.9.9", "b"))
        result = resolve(*reversed(files))
        self.assertIsNone(result.request)
        self.assertEqual(result.choices, (VersionChoice("3.8.8", files[:1]), VersionChoice("3.9.9", files[1:])))

    def test_unusable_versions_keep_their_kind(self) -> None:
        for value in (
            "maven-mvnd-1.0.3-linux-amd64.zip",
            "apache-maven-4.1.0-SNAPSHOT-bin.zip",
            "apache-maven-3.9-bin.zip",
            "company-maven.zip",
        ):
            with self.subTest(value=value):
                self.assertEqual(parse_distribution(value), "unsupported")
        for value in ("3.9", "3", "v3.9.9", "03.9.9", "3.9.9-tem", "4.1.0-SNAPSHOT", "latest", ">=3.9.9"):
            with self.subTest(value=value):
                self.assertEqual(parse_release(value), "invalid")

    def test_validates_only_emitted_request_forms(self) -> None:
        for value in ("latest", "3.9.9", "4.0.0-rc-5"):
            self.assertTrue(validate_request(value), value)
        for value in ("", "3", "3.9", "3.9.9\n", "3.9.9-bin", "maven-3.9.9"):
            self.assertFalse(validate_request(value), value)


class MavenProjectTests(ProjectTestCase):
    def test_reads_the_wrapper_without_its_url(self) -> None:
        name = ".mvn/wrapper/maven-wrapper.properties"
        files = {
            "plain": f"wrapperVersion=3.3.2\r\ndistributionUrl={CENTRAL}/3.9.9/apache-maven-3.9.9-bin.zip\r\n",
            "escaped": "distributionUrl = https\\://user\\:secret@example.com/apache-maven-3.8.8-bin.zip?token=secret\n",
            "relative": "distributionUrl: dist/apache-maven-3.6.3-bin.tar.gz\n",
            "repeated": "distributionUrl=a/apache-maven-3.6.3-bin.zip\ndistributionUrl=a/apache-maven-3.9.1-bin.zip\n",
            "comment": f"#distributionUrl={CENTRAL}/3.9.9/apache-maven-3.9.9-bin.zip\n",
            "blank": "distributionUrl=\nwrapperUrl=https://example.com/maven-wrapper-3.3.2.jar\n",
        }
        for directory, content in files.items():
            self.write(f"{directory}/{name}", content)
        evidence = self.evidence("maven")
        self.assertEqual(
            {item.path[0]: item.value for item in evidence},
            {
                "plain": "apache-maven-3.9.9-bin.zip",
                "escaped": "apache-maven-3.8.8-bin.zip",
                "relative": "apache-maven-3.6.3-bin.tar.gz",
                "repeated": "apache-maven-3.9.1-bin.zip",
                "comment": None,
                "blank": None,
            },
        )
        self.assertNotIn("secret", str(self.detect()))

    def test_generates_mise_requests(self) -> None:
        url = f"distributionUrl={CENTRAL}/3.9.9/apache-maven-3.9.9-bin.zip\n"
        cases = (
            ({"pom.xml": "<project/>"}, {"java": "latest", "maven": "latest"}),
            (
                {"pom.xml": "<project/>", ".mvn/wrapper/maven-wrapper.properties": url},
                {"java": "latest", "maven": "3.9.9"},
            ),
            ({".sdkmanrc": "maven=3.8.8\n"}, {"java": "latest", "maven": "3.8.8"}),
        )
        for index, (files, expected) in enumerate(cases):
            with self.subTest(files=files):
                for name, content in files.items():
                    self.write(f"{index}/{name}", content)
                _, tools = self.generate(self.root / str(index))
                self.assertEqual(tools, expected)
