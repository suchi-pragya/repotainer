import unittest

from repotainer.detection.model import Evidence, ToolEvidence
from repotainer.detection.rules.java import (
    parse_enforcer,
    parse_level,
    parse_script_level,
    parse_sdkman,
    parse_toolchain,
    parse_version_file,
    validate_request,
)
from repotainer.version_resolution import VersionChoice, VersionResolution
from tests.support import ProjectTestCase, resolve_builtin


def level(value: str, *directory: str) -> Evidence:
    field = ("properties", "maven.compiler.release")
    return Evidence((*directory, "pom.xml"), field, value, ("java", "property-release"))


def enforcer(value: str) -> Evidence:
    return Evidence(("pom.xml",), ("maven-enforcer-plugin", "requireJavaVersion"), value, ("java", "enforcer"))


def version_file(value: str, *directory: str) -> Evidence:
    return Evidence((*directory, ".java-version"), value=value, source=("java", "version-file"))


def sdkman(value: str) -> Evidence:
    return Evidence((".sdkmanrc",), ("java",), value, ("java", "sdkmanrc"))


def script(value: str, field: str = "sourceCompatibility", *directory: str) -> Evidence:
    return Evidence((*directory, "build.gradle"), tuple(field.split(".")), value, ("java", f"groovy-{field}"))


def toolchain(value: str, *directory: str) -> Evidence:
    return script(f"JavaLanguageVersion.of({value})", "java.toolchain.languageVersion", *directory)


def daemon(value: str) -> Evidence:
    path = ("gradle", "gradle-daemon-jvm.properties")
    return Evidence(path, ("toolchainVersion",), value, ("java", "daemon"))


def resolve(*evidence: Evidence) -> VersionResolution:
    return resolve_builtin(ToolEvidence("java", evidence))


def pom(properties: str = "", build: str = "", rest: str = "") -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<project xmlns="http://maven.apache.org/POM/4.0.0">'
        f"<properties>{properties}</properties><build>{build}</build>{rest}</project>"
    )


def plugin(name: str, body: str) -> str:
    return f"<plugins><plugin><artifactId>{name}</artifactId>{body}</plugin></plugins>"


class JavaVersionTests(unittest.TestCase):
    def test_selects_requests_without_diagnostics(self) -> None:
        cases = (
            ((level("17"),), "17"),
            ((level("1.8"),), "8"),
            # Java 8 is the oldest release that Temurin has, and it compiles for older levels
            ((level("1.7"),), "8"),
            # Versions are compared by number
            ((level("1.8", "a"), level("9", "b"), level("11", "c")), "11"),
            ((level("8"), enforcer("[17,)")), "17"),
            ((level("8"), enforcer("[17.0.6,22)")), "17.0.6"),
            ((level("21"), enforcer("1.8.0")), "21"),
            ((version_file("21"), level("17")), "21"),
            ((version_file("17.0.9"), level("17")), "17.0.9"),
            ((version_file("17"), enforcer("[17.0.6,)")), "17"),
            ((version_file("1.8"),), "8"),
            ((version_file("1.8.0_392"),), "8.0.392"),
            ((version_file("21.0.5+11.0.LTS"),), "21.0.5"),
            ((version_file("corretto-21"), level("17")), "corretto-21"),
            ((version_file("corretto-21.0.5.11.1"),), "corretto-21.0.5.11.1"),
            ((version_file("21"), sdkman("21.0.5-tem")), "temurin-21.0.5"),
            ((sdkman("21.0.13.1+2-tem"),), "temurin-21.0.13.1"),
            ((script("JavaVersion.VERSION_1_8"),), "8"),
            ((script("'11'"), script("17", "options.release")), "17"),
            ((script("11"), version_file("17")), "17"),
            ((script("11"), daemon("21")), "21"),
            ((toolchain("17"), script("11")), "17"),
            ((toolchain("17"), version_file("17.0.9")), "17.0.9"),
            ((daemon("21"), version_file("corretto-21")), "corretto-21"),
            # Temurin never had these releases
            ((toolchain("14"),), "openjdk-14"),
            ((level("14"),), "openjdk-14"),
            ((version_file("12.0.2"),), "openjdk-12.0.2"),
            ((version_file("zulu-13"),), "zulu-13"),
        )
        for evidence, expected in cases:
            with self.subTest(evidence=evidence):
                self.assertEqual(resolve(*evidence), VersionResolution("java", expected))
                self.assertEqual(resolve(*reversed(evidence)), VersionResolution("java", expected))

    def test_pom_sets_aside_an_older_version_file(self) -> None:
        for kept, ignored in ((level("21"), version_file("17")), (enforcer("[17.0.6,)"), sdkman("17.0.1-tem"))):
            with self.subTest(kept=kept, ignored=ignored):
                result = resolve(ignored, kept)
                self.assertEqual(result.request, "21" if kept.value == "21" else "17.0.6")
                self.assertEqual([item.ignored for item in result.diagnostics], [(ignored,)])

    def test_toolchain_sets_aside_other_java_lines(self) -> None:
        for kept, ignored in ((toolchain("17"), daemon("21")), (toolchain("17"), version_file("21"))):
            with self.subTest(ignored=ignored):
                result = resolve(ignored, kept)
                self.assertEqual(result.request, "17")
                self.assertEqual([item.ignored for item in result.diagnostics], [(ignored,)])
        result = resolve(daemon("21"), version_file("17"))
        self.assertEqual(result.request, "21")

    def test_conflicting_toolchains_offer_both(self) -> None:
        scripts = (toolchain("17", "a"), toolchain("21", "b"))
        result = resolve(*reversed(scripts))
        self.assertIsNone(result.request)
        self.assertEqual(result.choices, (VersionChoice("17", scripts[:1]), VersionChoice("21", scripts[1:])))

    def test_conflicting_version_files_offer_both(self) -> None:
        for first, second in (("17", "21"), ("corretto-21", "zulu-21")):
            with self.subTest(first=first, second=second):
                files = (version_file(first, "a"), version_file(second, "b"))
                result = resolve(*reversed(files))
                self.assertIsNone(result.request)
                self.assertEqual(result.choices, (VersionChoice(first, files[:1]), VersionChoice(second, files[1:])))

    def test_unusable_versions_keep_their_kind(self) -> None:
        cases = (
            (parse_level, ("${jdk}", "${java.version}"), ("17.0", "17.0.2", "1.8.0", "v17", "017", ">=17", "[17,)")),
            (
                parse_enforcer,
                ("(17,)", "(,17]", "[11,12),[17,)", "1.8.0-202", "${jdk}"),
                ("v17", "^17", "17+", "[17", "[a,)"),
            ),
            (
                parse_version_file,
                ("system", "openjdk64-11.0.2", "graalvm64-21", "17-ea", "1.7", "7", "temurin-7"),
                ("v17", ">=17", "17.x", "latest", "17 21", "-17"),
            ),
            (
                parse_script_level,
                ("javaVersion", "libs.versions.java.get()", "isCi ? 17 : 21", '"$java"', "JvmTarget.JVM_17.target"),
                ("'v17'", "017", "17.0.2", "'>=17'"),
            ),
            (parse_toolchain, ("JavaLanguageVersion.of(7)", "JavaLanguageVersion.of(jdk)"), ("'latest'",)),
            (parse_sdkman, ("21.0.5-amzn", "21.0.5.fx-zulu", "7.0.1-tem"), ("21.0.5", "tem", "21-", "latest")),
        )
        for parse, unsupported, invalid in cases:
            for kind, values in (("unsupported", unsupported), ("invalid", invalid)):
                for value in values:
                    with self.subTest(parse=parse.__name__, value=value):
                        self.assertEqual(parse(value), kind)

    def test_unusable_declarations_leave_the_others(self) -> None:
        result = resolve(sdkman("21.0.5-amzn"), level("21"))
        self.assertEqual(result.request, "21")
        self.assertIn("unsupported version declaration", result.diagnostics[0].message)

    def test_validates_only_emitted_request_forms(self) -> None:
        for value in ("latest", "8", "17.0.9", "21.0.13.1", "openjdk-14", "corretto-21.0.5.11.1", "semeru-openj9-21"):
            self.assertTrue(validate_request(value), value)
        for value in ("", "0", "017", "17.x", "17\n", "temurin", "temurin-", "banana-17", "21.0.5+11", "17-ea"):
            self.assertFalse(validate_request(value), value)


class JavaProjectTests(ProjectTestCase):
    def values(self) -> dict[tuple[str, str], str]:
        return {
            (item.path[0], ".".join(item.field or ())): item.value
            for item in self.evidence("java")
            if item.value is not None and item.source is not None and item.source[0] == "java"
        }

    def test_reads_pom_declarations(self) -> None:
        compiler = "maven-compiler-plugin"
        files = {
            "properties": pom(
                "<java.version>17</java.version><maven.compiler.source> 11 </maven.compiler.source>"
                "<maven.compiler.testRelease>21</maven.compiler.testRelease>"
            ),
            "plugin": pom("", plugin(compiler, "<configuration><release>17</release></configuration>")),
            "managed": pom(
                "",
                "<pluginManagement>"
                + plugin(compiler, "<configuration><source>11</source><target>11</target></configuration>")
                + "</pluginManagement>"
                + plugin(compiler, "<configuration><source>17</source></configuration>"),
            ),
            "reference": pom(
                "<jdk>${base}</jdk><base>21</base><maven.compiler.release>${jdk}</maven.compiler.release>",
                plugin(compiler, "<configuration><target>${elsewhere}</target></configuration>"),
            ),
            "loop": pom("<java.version>${java.version}</java.version>"),
            "enforcer": pom(
                "<jdk>[17,)</jdk>",
                plugin(
                    "maven-enforcer-plugin",
                    "<executions><execution><configuration><rules><requireJavaVersion><version>${jdk}</version>"
                    "</requireJavaVersion></rules></configuration></execution></executions>",
                ),
            ),
            "elsewhere": pom(
                "<!-- <java.version>17</java.version> --><java.version/>",
                plugin("other-plugin", "<configuration><release>17</release></configuration>"),
                "<profiles><profile><properties><java.version>21</java.version></properties></profile></profiles>",
            ),
            "no-namespace": "<project><properties><java.version>17</java.version></properties></project>",
            "other-root": "<settings><properties><java.version>17</java.version></properties></settings>",
        }
        for directory, content in files.items():
            self.write(f"{directory}/pom.xml", content)
        self.assertEqual(
            self.values(),
            {
                ("properties", "properties.java.version"): "17",
                ("properties", "properties.maven.compiler.source"): "11",
                ("properties", "properties.maven.compiler.testRelease"): "21",
                ("plugin", f"{compiler}.release"): "17",
                ("managed", f"{compiler}.source"): "17",
                ("managed", f"{compiler}.target"): "11",
                ("reference", "properties.maven.compiler.release"): "21",
                ("reference", f"{compiler}.target"): "${elsewhere}",
                ("loop", "properties.java.version"): "${java.version}",
                ("enforcer", "maven-enforcer-plugin.requireJavaVersion"): "[17,)",
                ("no-namespace", "properties.java.version"): "17",
            },
        )
        # Every pom.xml establishes both tools, including those without a version
        for tool in ("java", "maven"):
            self.assertEqual({item.path[0] for item in self.evidence(tool)}, set(files))

    def test_reads_gradle_scripts(self) -> None:
        toolchain, kotlin = "java.toolchain.languageVersion", "kotlin.jvmToolchain"
        source, target, release = "sourceCompatibility", "targetCompatibility", "options.release"
        jdk17 = "JavaLanguageVersion.of(17)"
        cases = (
            # Blocks, dotted names, and the ways to set a value
            (f"java {{\n  toolchain {{\n    languageVersion = {jdk17}\n  }}\n}}", {toolchain: jdk17}),
            (f"java {{ toolchain {{ languageVersion.set({jdk17}) }} }}", {toolchain: jdk17}),
            (f"java.toolchain.languageVersion =\n    {jdk17};", {toolchain: jdk17}),
            ("java.toolchain.languageVersion.set(\n  JavaLanguageVersion.of(17)\n)", {toolchain: jdk17}),
            (f"configure<JavaPluginExtension> {{ toolchain {{ languageVersion = {jdk17} }} }}", {toolchain: jdk17}),
            ("kotlin {\n  jvmToolchain(17)\n}", {kotlin: "17"}),
            (f"kotlin {{ jvmToolchain {{ languageVersion = {jdk17} }} }}", {kotlin: jdk17}),
            ("sourceCompatibility = 1.8\ntargetCompatibility '11'", {source: "1.8", target: "'11'"}),
            ("sourceCompatibility = targetCompatibility = 17", {source: "17"}),
            ("subprojects { java { sourceCompatibility JavaVersion.VERSION_17 } }", {source: "JavaVersion.VERSION_17"}),
            ("project(':app') { sourceCompatibility = 17 }", {source: "17"}),
            ("tasks.withType<JavaCompile>().configureEach { options.release.set(17) }", {release: "17"}),
            ("tasks.withType(JavaCompile) { options.release = 17 }", {release: "17"}),
            ('tasks { named<JavaCompile>("compileJava") { options.release = 17 } }', {release: "17"}),
            ("compileJava.options.release = 8\ncompileTestJava { options.release = 17 }", {release: "17"}),
            # A plain value set once in the same script
            ("def jdk = '17'\nsourceCompatibility = jdk", {source: "'17'"}),
            ("ext { jdk = 17 }\njava.sourceCompatibility = project.ext.jdk", {source: "17"}),
            ("val jdk: Int = 17\nkotlin { jvmToolchain(jdk) }", {kotlin: "17"}),
            ("def jdk = 17\nif (ci) { jdk = 21 }\nsourceCompatibility = jdk", {source: "jdk"}),
            # Code stays as written
            ("kotlin { jvmToolchain(libs.versions.java.get().toInt()) }", {kotlin: "libs.versions.java.get().toInt()"}),
            # Comments, strings, conditions, and other blocks declare nothing
            ("// sourceCompatibility = 17\n/* sourceCompatibility = 17\n*/", {}),
            ('println \'x\'; def text = """\nsourceCompatibility = 17\n"""', {}),
            ("if (ci) { sourceCompatibility = 17 } else { sourceCompatibility = 21 }", {}),
            # Android's compile options
            (
                "android {\n  compileOptions {\n    sourceCompatibility JavaVersion.VERSION_17\n"
                "    targetCompatibility = JavaVersion.VERSION_21\n  }\n}",
                {source: "JavaVersion.VERSION_17", target: "JavaVersion.VERSION_21"},
            ),
            ("android.compileOptions.sourceCompatibility = 17", {source: "17"}),
            ("def jdk = 17\nandroid { compileOptions { sourceCompatibility jdk } }", {source: "17"}),
            ("configure<LibraryExtension> { compileOptions { sourceCompatibility = 17 } }", {source: "17"}),
            (
                "extensions.configure<com.android.build.api.dsl.ApplicationExtension> {\n"
                "  compileOptions { sourceCompatibility = 17 }\n}",
                {source: "17"},
            ),
            (
                "android { compileOptions { sourceCompatibility = JavaVersion.VERSION_1_8 } }",
                {source: "JavaVersion.VERSION_1_8"},
            ),
            ("def jdk = 11\nandroid { compileOptions { sourceCompatibility jdk } }", {source: "11"}),
            ("sourceCompatibility = 8\nandroid { compileOptions { sourceCompatibility = 11 } }", {source: "11"}),
            ("android { compileOptions { sourceCompatibility = versions.java } }", {source: "versions.java"}),
            ("android { defaultConfig { sourceCompatibility = 17 } }", {}),
            ("android { if (ci) { compileOptions { sourceCompatibility = 17 } } }", {}),
            (f"tasks.test {{ javaLauncher = javaToolchains.launcherFor {{ languageVersion = {jdk17} }} }}", {}),
            ("println(java.sourceCompatibility)\nif (sourceCompatibility == 17) println('x')", {}),
            # Braces and slashes inside strings do not change the blocks
            ("url = 'https://example.com/{'\nx = ~/[}\"]/\nsourceCompatibility = 17 // {", {source: "17"}),
            ("}\nsourceCompatibility = 17", {}),
        )
        for index, (content, _) in enumerate(cases):
            self.write(f"{index}/build.gradle", content)
            self.write(f"k{index}/conventions.gradle.kts", f"\ufeff{content}".replace("\n", "\r\n"))
        values = self.values()
        for index, (content, expected) in enumerate(cases):
            for directory in (str(index), f"k{index}"):
                with self.subTest(content=content, directory=directory):
                    found = {field: value for (name, field), value in values.items() if name == directory}
                    self.assertEqual(found, expected)

    def test_reads_large_gradle_scripts_quickly(self) -> None:
        size = 200_000
        for index, content in enumerate((
            "(" * size,
            " " * size,
            "x(" + " " * size,
            "a." * size,
            "{" * size,
            "/" * size,
        )):
            self.write(f"{index}/build.gradle", f"sourceCompatibility = 17\n{content}")
        self.assertEqual(set(self.values().values()), {"17"})

    def test_reads_the_gradle_daemon_file(self) -> None:
        content = "#generated\ntoolchainUrl.LINUX.X86_64=https\\://example.com/21\ntoolchainVersion=21\n"
        self.write("app/gradle/gradle-daemon-jvm.properties", content)
        self.assertEqual(self.values(), {("app", "toolchainVersion"): "21"})

    def test_reads_version_files(self) -> None:
        self.write("plain/.java-version", "\ufeff\n# local\n21.0.5 # pinned\n17\n")
        self.write("both/.sdkmanrc", "# sdk env\njava = 21.0.5-tem\nmaven=3.9.9\n")
        self.write("gradle/.sdkmanrc", "gradle=8.10\n")
        self.assertEqual(self.values(), {("plain", ""): "21.0.5", ("both", "java"): "21.0.5-tem"})

    def test_generates_mise_requests(self) -> None:
        wrapper = "distributionUrl=https://example.com/apache-maven-3.9.9-bin.zip\n"
        cases = (
            ({"pom.xml": pom()}, {"java": "latest", "maven": "latest"}),
            (
                {
                    "pom.xml": pom("<java.version>17</java.version>"),
                    ".mvn/wrapper/maven-wrapper.properties": wrapper,
                },
                {"java": "17", "maven": "3.9.9"},
            ),
            (
                {"pom.xml": pom("<java.version>17</java.version>"), ".java-version": "corretto-21\n"},
                {"java": "corretto-21", "maven": "latest"},
            ),
            ({".sdkmanrc": "java=21.0.5-tem\n"}, {"java": "temurin-21.0.5"}),
            ({"build.gradle": "", ".java-version": "21\n"}, {"java": "21", "gradle": "latest"}),
            (
                {"app/build.gradle": "android { compileOptions { sourceCompatibility JavaVersion.VERSION_17 } }"},
                {"java": "17", "gradle": "latest"},
            ),
            (
                {"app/build.gradle": "android { compileOptions { sourceCompatibility JavaVersion.VERSION_1_8 } }"},
                {"java": "8", "gradle": "latest"},
            ),
            (
                {"build.gradle": "sourceCompatibility = '11'\n", ".java-version": "17\n"},
                {"java": "17", "gradle": "latest"},
            ),
        )
        for index, (files, expected) in enumerate(cases):
            with self.subTest(files=files):
                for name, content in files.items():
                    self.write(f"{index}/{name}", content)
                _, tools = self.generate(self.root / str(index))
                self.assertEqual(tools, expected)
