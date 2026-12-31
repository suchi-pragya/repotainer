# Gradle tool rule

- **Date:** 2026-12-31
- **Status:** Gradle support was requested in conversation on 2026-12-31. The details below have not been reviewed separately, and no EGM review was held.
- **Implementation:** Implemented and [verified locally](#implementation-verification).

## Overview

Repotainer detects Gradle projects and requests Gradle and Java from Mise, using the versions the project declares. The rule uses the shared [tool version contract](tool-version-rules.md) and extends the [Java rule](java-maven-tool-rule.md). It keeps no list of current releases and does not check whether the requested Gradle works with the requested Java. [Gradle rule](../../src/repotainer/detection/rules/gradle.py) · [Script reader](../../src/repotainer/detection/rules/gradle_script.py)

Toolchain vendors, the Android SDK, other Android settings, version catalogs, `gradle.properties`, Kotlin's `jvmTarget`, and dependency installation are out of scope.

## Evidence and precedence

A regular file named `build.gradle`, `settings.gradle`, `gradle-wrapper.properties`, or either script with the `.kts` ending, or a `gradle` line in `.sdkmanrc`, establishes Gradle. Gradle runs on Java, so each of them establishes Java too.

### Gradle

| Tier | Source | Meaning |
| --- | --- | --- |
| 1 | `distributionUrl` in `gradle-wrapper.properties` | The Gradle that the project's `gradlew` script downloads. [Gradle Wrapper](https://docs.gradle.org/current/userguide/gradle_wrapper.html) |
| 2 | `gradle` in `.sdkmanrc` | The Gradle that SDKMAN selects. |

### Java

| Tier | Source | Meaning |
| --- | --- | --- |
| 1 | `java.toolchain.languageVersion` and `kotlin.jvmToolchain` in a build script | The one Java line that compiles the code. [Toolchains](https://docs.gradle.org/current/userguide/toolchains.html) |
| 1 | `sourceCompatibility`, `targetCompatibility`, and `options.release` in a build script | The Java level that the code is compiled for. This is a minimum. |
| 1 | `sourceCompatibility` and `targetCompatibility` in Android's `compileOptions` block | The same minimum for an Android project. |
| 2 | `toolchainVersion` in `gradle-daemon-jvm.properties` | The one Java line that runs Gradle. [Daemon JVM criteria](https://docs.gradle.org/current/userguide/gradle_daemon.html#sec:daemon_jvm_criteria) |
| 3 | `.java-version` and `java` in `.sdkmanrc` | The Java that a version manager selects. |

Maven's `pom.xml` values share tier 1.

The toolchain ranks above the daemon file because the daemon file normally carries its own download links, so Gradle can fetch that Java itself. Downloading a toolchain needs a plugin that the project may not have.

## Read the build script without running it

A Gradle script is a program, and only Gradle can evaluate all of it. Running it would execute the project's code, so Repotainer never does. It reads a value only when the script states it plainly in a place with one known meaning.

- Every file ending in `.gradle` or `.gradle.kts` is read. Shared settings often live in scripts under `buildSrc` or `build-logic`, and some projects rename their build files.
- The reader separates comments, strings, and blocks, then looks at assignments. It follows `java`, `kotlin`, `android` with its `compileOptions`, and Java compile task blocks, and blocks that apply settings to projects, such as `allprojects`, `subprojects`, and `plugins.withId`.
- Everything inside another block is skipped, including `if`, loops, functions, other Android settings, and test launchers. A value there may not apply.
- A variable is followed only when the same script sets it once, to a plain value.
- A known setting with any other value, such as `libs.versions.java.get()`, stays as written and produces a warning.
- A script that sets a level for several tasks gives the highest one.

When no Java version can be read, Java is `latest`, as for other tools. If a setting was found but not understood, the warning names the file and the setting. Adding a `.java-version` file fixes the version.

An Android project states its level in `android { compileOptions { ... } }`, or in a `configure<...Extension>` block for one of the Android extensions. It is read like any other level. The Android SDK is not installed, so the generated container cannot build an app without it.

## Formats

| Source | Supported | Recognized but unsupported |
| --- | --- | --- |
| Toolchain | `JavaLanguageVersion.of(17)`, `jvmToolchain(17)` | Code, and versions before 8 |
| Levels | `17`, `'17'`, `1.8`, `JavaVersion.VERSION_17`, `JavaVersion.toVersion('17')` | Code |
| `toolchainVersion` | `21` | Versions before 8 |
| `distributionUrl` | `gradle-<version>-bin.zip` or `-all.zip` | Release candidates, milestones, nightly builds, and renamed files |
| `gradle` in `.sdkmanrc` | `8.10`, `8.10.2` | Release candidates and milestones |

Only the file name of `distributionUrl` is kept, because the URL can contain a password.

Gradle names a first release `8.10`. Mise names it `8.10.0` and reads `8.10` as the newest patch, so `8.10` is requested as `8.10.0`. Mise lists no release candidates or milestones.

## Request selection

Selection is offline.

| Evidence | Request |
| --- | --- |
| `build.gradle` without versions | `java = "latest"`, `gradle = "latest"` |
| Wrapper for Gradle 8.10 | `gradle = "8.10.0"` |
| Toolchain 17 | `java = "17"` |
| `sourceCompatibility` 1.8 | `java = "8"` |
| `sourceCompatibility` 11, `.java-version` `17` | `java = "17"` |
| Android level 17 | `java = "17"` |
| Android level 1.8 | `java = "8"` |
| Toolchain 17, daemon file 21 | `java = "17"`, with a warning that the daemon file was set aside |
| Toolchain 17 in one project, 21 in another | A decision. An unattended run exits with status `2` |

## Trade-offs

- Gradle 9 needs Java 17 or newer to run. A project that uses Gradle 9 and declares only an older level gets that older Java, and Gradle then stops with a message that says so. A `.java-version` file with `17` fixes it. It was decided in conversation on 2026-12-31 not to raise the version automatically. Repotainer uses the version a project declares, and a declared combination that does not work is for the project to fix.
- In the same way, a project with an old Gradle and no readable Java version gets the newest Java, which that Gradle may not support.
- A toolchain that names a vendor still gets Temurin. Gradle then downloads the named one if the project allows it, and otherwise fails.
- A daemon file without download links fails when a different toolchain is installed.
- Scripts in test fixtures and samples count, as they do for other tools.
- Android's Gradle plugin needs Java 17 to run since version 8.0. An Android project that uses it and declares only level 8 or 11 gets that older Java, and the build stops. This follows the same decision as Gradle 9: the declared version is used, and the project fixes the combination. [Android Gradle plugin 8.0](https://developer.android.com/build/releases/agp-8-0-0-release-notes)

## Alternatives considered

- **Leave out Android levels below 17.** This was built first, because such a level cannot run a current Android build. It was removed the same day, because Repotainer does not adjust declared versions for what works together.
- **Choose Java from the Android plugin version.** This needs a table of which plugin works with which Java, and Repotainer keeps none.
- **Run Gradle to ask for the version.** This gives the exact answer, but it executes the project's code, needs Java and Gradle first, and uses the network.
- **Search the script with simple text patterns.** This is shorter, but it also finds comments, conditions, and Java versions used only to run tests.
- **Read only the wrapper.** This leaves Java at `latest` for nearly every Gradle project.

## Implementation verification

Verified on 2026-12-31 in the uncommitted working tree based on `22b414fb`, using the local project environment on Linux.

- The full suite ran 214 tests, with the Windows junction test skipped on Linux. All others passed. [Gradle tests](../../tests/tools/test_gradle.py) and [Java tests](../../tests/tools/test_java.py) cover script reading, formats, precedence, and the generated `mise.toml` through the normal CLI.
- Repotainer generated setups for seven sample projects, and the Dev Containers CLI 0.93.0 built and started each one. Except where noted, Gradle compiled the project, passed its JUnit test, and ran the program.

| Sample | Java | Gradle |
| --- | --- | --- |
| Toolchain 17, wrapper for 8.10 | Temurin 17.0.21.1 | 8.10 |
| No versions, Kotlin script | Temurin 27.0.1.1, the newest that day | 9.9.4, the newest that day |
| Level `1.8` from a variable in a `buildSrc` script, Gradle 7.6 in `.sdkmanrc` | Temurin 8.0.514 | 7.6 |
| Level 17, `.java-version` `corretto-21` | Corretto 21.0.13.1 | 9.9.4 |
| Toolchain 17, daemon file 21 | Temurin 17.0.21.1 | 9.9.4 |
| Level 1.8, wrapper for 9.9.4 | Temurin 8.0.514 | 9.9.4 |
| All twelve supported tools | Temurin 17.0.21.1 | 9.9.4 |

- The daemon sample first failed, because its hand-written daemon file had no download links. After `gradle updateDaemonJvm` generated them, Gradle downloaded Java 21 for itself and the build passed.
- The level 1.8 sample with Gradle 9.9.4 failed with "Gradle requires JVM 17 or later to run". It passed with Java 17, which a dry run confirmed is the request once `.java-version` contains `17`.
- In the first sample, a generated `gradlew` script also built the project with Gradle 8.10. In the same container, Mise installed 8.10.2 for `8.10` and could not install `9.0.0-rc-1`.
- In the all-tools sample, each tool ran with the expected version.
- Dry runs before and after the change gave the same output for 14 samples without Gradle and for the Repotainer repository.
- Version selection ran on the build files of 24 public projects, without building them. It gave Java 17 for spring-petclinic and Spring Boot, 21 for OkHttp, 25 for Paper, and 8 for Eureka. Spotless takes its version from a catalog and got `latest` with a warning. Kafka got Java 11 with Gradle 9.9.3, which is the Gradle 9 limitation above. ktor-samples needed a decision, because its samples use different toolchains.
- The website built, and the Supported tools page lists Gradle.

The containers were not opened in VS Code.

### Android levels

Verified on 2026-12-31 in an uncommitted working tree based on `0d356c51`.

- [Java tests](../../tests/tools/test_java.py) cover the block forms, old and new levels, code, and the generated `mise.toml`.
- Dry runs on 310 public repositories, without running their code, changed only Java. Eighteen Android projects went from `latest` to the level they state: eleven to 17, one to 21, one to 11, and five to 8. One went from 17 to 21 because one of its modules states 21. No repository needed a new decision.
- Repotainer generated setups for two small Android projects, and the Dev Containers CLI 0.93.0 built and started both. The check in each one was to list the tasks of the app module, which loads the Android plugin.

| Sample | Java | Gradle | Android plugin | Result |
| --- | --- | --- | --- | --- |
| Level 17 | Temurin 17.0.21.1 | 8.13 | 8.13.0 | Loaded. It failed with the newest Java, 27.0.1.1 |
| Level 1.8 | Temurin 8.0.514 | 9.5.0 | 9.3.1 | Stopped with "Gradle requires JVM 17 or later to run", the limitation above. It loaded with Java 17 and with the newest Java |

No app was built, because that needs the Android SDK. The containers were not opened in VS Code.
