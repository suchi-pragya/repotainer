# Java and Maven tool rules

- **Date:** 2026-12-31
- **Status:** Java support with Maven was requested in conversation on 2026-12-31. The details below have not been reviewed separately, and no EGM review was held.
- **Implementation:** Implemented and [verified locally](#implementation-verification).

## Overview

Repotainer detects Maven projects and requests Java and Maven from Mise, using the versions the project declares. Both rules use the shared [tool version contract](tool-version-rules.md). They keep no list of current releases and do not check whether the requested Maven works with the requested Java. [Java rule](../../src/repotainer/detection/rules/java.py) · [Maven rule](../../src/repotainer/detection/rules/maven.py)

Maven's own toolchain files, `.tool-versions`, parent files outside the scan, profiles, Maven Daemon, and dependency installation are out of scope.

## Gradle projects

Gradle is planned as a separate change. Until then, Repotainer requests nothing for Gradle, and a Gradle build file does not add Java. The Java version of a Gradle project is usually in its build script, which Repotainer does not read, and requesting the newest Java instead could break an older Gradle.

A Gradle project with a `.java-version` file, or a `java` line in `.sdkmanrc`, gets that Java. Its own `gradlew` script can then download Gradle.

## Evidence and precedence

A regular file named `pom.xml` or `maven-wrapper.properties`, or a `maven` line in `.sdkmanrc`, establishes Maven. Maven runs on Java, so each of them establishes Java too.

### Java

| Tier | Source | Meaning |
| --- | --- | --- |
| 1 | `java.version` and `maven.compiler.*` properties in `pom.xml` | The Java level that the code is compiled for. Spring Boot's parent file reads `java.version`. |
| 1 | The same options in the `maven-compiler-plugin` configuration | The same, set on the plugin. [Compiler plugin](https://maven.apache.org/plugins/maven-compiler-plugin/compile-mojo.html) |
| 1 | `requireJavaVersion` in the `maven-enforcer-plugin` configuration | The Java versions that may run the build. [Enforcer rule](https://maven.apache.org/enforcer/enforcer-rules/requireJavaVersion.html) |
| 2 | `.java-version` | The Java that jEnv, Mise, or a workflow selects. |
| 2 | `java` in `.sdkmanrc` | The Java that SDKMAN selects. |

The compiler options are `release`, `source`, `target`, `testRelease`, `testSource`, and `testTarget`.

Every tier 1 value is a minimum, because a JDK can compile for older levels but not for newer ones. Tier 1 values therefore never conflict with each other, and the highest one wins. A version file inside that limit is kept, so `.java-version` `21` with level `17` gives 21.

`pom.xml` ranks first because an older JDK cannot build the project, whatever the version file says. This is the same order as `go.mod` and `.go-version` for [Go](go-tool-rule.md).

### Maven

| Tier | Source | Meaning |
| --- | --- | --- |
| 1 | `distributionUrl` in `maven-wrapper.properties` | The Maven that the project's `mvnw` script downloads. [Maven Wrapper](https://maven.apache.org/tools/wrapper/) |
| 2 | `maven` in `.sdkmanrc` | The Maven that SDKMAN selects. |

`prerequisites` and the enforcer rule `requireMavenVersion` are not read. They are nearly always minimums, and the newest Maven, which a project without a wrapper gets, already satisfies those.

## Extraction

- `read_xml` was added to the shared reader. It has the same size limit and path checks as the others, follows the encoding that the file declares, and refuses files that declare entities.
- Only values in the file itself count. A value such as `${jdk}` is looked up in the same file's `properties`, up to five steps. If it is defined elsewhere, it stays as written and produces a warning.
- `build/plugins` is read before `build/pluginManagement`. Settings inside a compiler plugin `execution` are not read. `profiles` are not read, because Repotainer cannot tell which are active.
- Only the file name of `distributionUrl` is kept. The URL can contain a user name and password, and Repotainer prints its evidence.
- `.java-version` uses the first line that is not blank or a comment.

## Formats

| Source | Supported | Recognized but unsupported |
| --- | --- | --- |
| Compiler options and `java.version` | `17`, `1.8` | `${name}` defined elsewhere |
| `requireJavaVersion` | `17`, `[17,)`, `[17.0.6,22)`, `[17]` | Several ranges, an excluded or missing lower end, and update numbers after `-` |
| `.java-version` | `21`, `21.0.5`, `1.8`, `1.8.0_392`, a `+` build, which is dropped, and a Mise vendor name such as `corretto-21` | jEnv names such as `openjdk64-11.0.2`, other vendors, early-access builds, `system`, and versions before 8 |
| `java` in `.sdkmanrc` | Temurin identifiers such as `21.0.5-tem` | Other vendors |
| `distributionUrl` | `apache-maven-<version>-bin.zip` or `.tar.gz`, with a full version, including `-rc-5` and similar | Snapshots, Maven Daemon, and renamed files |
| `maven` in `.sdkmanrc` | A full version | None |

Unsupported and invalid values each produce a warning, and the remaining declarations still count.

SDKMAN identifiers from other vendors are left out because SDKMAN and Mise can number the same build differently. For example, Mise lists Zulu by Zulu's own version, not the Java version.

## Request selection

Selection is offline.

| Evidence | Request |
| --- | --- |
| `pom.xml` without versions | `java = "latest"`, `maven = "latest"` |
| `maven.compiler.release` `17` | `java = "17"` |
| `maven.compiler.source` `1.8` | `java = "8"` |
| `maven.compiler.release` `8`, `requireJavaVersion` `[17,)` | `java = "17"` |
| `maven.compiler.release` `17`, `.java-version` `corretto-21` | `java = "corretto-21"` |
| `maven.compiler.release` `21`, `.java-version` `17` | `java = "21"`, with a warning that `.java-version` was set aside |
| `maven.compiler.release` `14` | `java = "openjdk-14"` |
| `distributionUrl` for Maven 3.9.9 | `maven = "3.9.9"` |

A version without a vendor installs Temurin, the default in Mise. [Mise Java](https://mise.jdx.dev/lang/java.html)

Two fixed facts about past releases are built in. They do not need updating, because Temurin does not add builds for old releases:

- Levels below 8 request Java 8. It compiles for them, and Temurin has nothing older.
- Temurin has no Java 9, 10, 12, 13, 14, or 15, so these are requested as `openjdk-<version>`.

As with [Go](go-tool-rule.md#why-not-request-the-newest-go) and [Rust](rust-tool-rule.md#why-not-request-the-newest-rust), a minimum requests the declared version, not the newest one.

## Trade-offs

- A library that compiles for Java 8 gets Java 8, even if one of its plugins needs a newer JDK. An enforcer rule or a `.java-version` file avoids this.
- The upper end of an enforcer range is not compared with a version file.
- A project that inherits its Java level from a parent file outside the repository gets `latest`.
- Projects in one repository whose wrappers name different Maven versions need a decision, and an unattended run exits with status `2`.
- `mvnw` downloads its own copy of Maven, even though the same version is installed.
- An exact version can be missing from Mise. The setup then fails when the container is created.

## Implementation verification

Verified on 2026-12-31 in the uncommitted working tree based on `e9cd33ba`, using the local project environment on Linux.

- The full suite ran 202 tests, with the Windows junction test skipped on Linux. All others passed. [Java tests](../../tests/tools/test_java.py) and [Maven tests](../../tests/tools/test_maven.py) cover extraction, formats, request selection, precedence, and the generated `mise.toml` through the normal CLI.
- Repotainer generated setups for five Maven sample projects, and the Dev Containers CLI 0.93.0 built and started each one. In each container, Maven downloaded its plugins and JUnit, compiled the project, passed its test, and packaged it, and the program ran.

| Sample | Java | Maven |
| --- | --- | --- |
| Level 17, wrapper for 3.9.9 | Temurin 17.0.21.1 | 3.9.9 |
| No versions | Temurin 27.0.1.1, the newest that day | 3.10.3, the newest that day |
| Compiler plugin level `${jdk}`, defined as `1.8` | Temurin 8.0.514 | 3.10.3 |
| Level 17, `.java-version` `corretto-21`, Maven 3.8.8 in `.sdkmanrc` | Corretto 21.0.13.1 | 3.8.8 |
| Level 14 | OpenJDK 14.0.2 | 3.10.3 |

- The Maven 3.8.8 sample first failed to compile, because that Maven uses compiler plugin 3.1 by default, which ignores `maven.compiler.release`. It passed after the sample named plugin version 3.13.0.
- In the first sample, a `mvnw` script created by the wrapper plugin also built the project with Maven 3.9.9.
- A sample that uses all eleven supported tools built in a Dev Container, and each tool ran with the expected version.
- Dry runs confirmed the warnings for a `.java-version` older than the compiler level and for a Corretto identifier in `.sdkmanrc`. Two different `.java-version` files, and two wrappers for different Maven versions, each stopped an unattended run with exit status `2`. A password in `distributionUrl` did not appear in the output.
- Mise 2026.12.21 installed Maven 3.5.4, 3.6.3, 3.8.8, 4.0.0-rc-4, and 4.0.0-rc-5 by exact version, although its list starts at 3.8.4. It could not install 3.3.9. It found no default build for Java 9, 12, or 14, and found OpenJDK builds for 9, 10, and 12 to 15. It also found no build for `11.0.2` or `8.0.202`.
- Dry runs before and after the change gave the same output for 14 samples without Java, including a Gradle project, and for the Repotainer repository.
- Dry runs on shallow clones of public projects gave Java 17 and Maven 3.10.2 for spring-petclinic, Java 17 for gson, Jenkins, and Maven itself, and Java 8 for commons-lang. The quarkus-quickstarts repository gave Java 21 and stopped for a decision, because its wrappers name different Maven versions. Their Dev Containers were not built.
- The website built, and the Supported tools page lists Java and Maven.

The containers were not opened in VS Code.
