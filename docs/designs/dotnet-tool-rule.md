# .NET tool rule

- **Date:** 2026-12-31
- **Status:** .NET support was requested in conversation on 2026-12-31. The details below have not been reviewed separately, and no EGM review was held.
- **Implementation:** Implemented and [verified locally](#implementation-verification).

## Overview

Repotainer detects projects for the .NET SDK and requests the SDK from Mise, using the version the project declares. The rule uses the shared [tool version contract](tool-version-rules.md) and keeps no list of releases. [.NET rule](../../src/repotainer/detection/rules/dotnet.py) · [Project file reader](../../src/repotainer/detection/rules/msbuild.py)

Workloads such as MAUI and Android, separate runtimes, NuGet settings, `dotnet-tools.json`, single-file programs, Unity, and package restore are out of scope.

## Evidence and precedence

These establish .NET:

- A file ending in `.csproj`, `.fsproj`, or `.vbproj` that names an SDK, as `<Project Sdk="Microsoft.NET.Sdk">` does. Older project files name none. They target the Windows .NET Framework and need Visual Studio or Mono, so they do not count. A file that cannot be read counts, with a warning.
- A `global.json` with an `sdk` or `msbuild-sdks` object. Other programs also use this name, for example for translations.
- A `Directory.Build.props` that sets a .NET version.

Solution files do not count, because C++ projects have them too.

| Tier | Source | Meaning |
| --- | --- | --- |
| 1 | `sdk.version` and `sdk.rollForward` in `global.json` | The SDK that the `dotnet` command accepts. [global.json](https://learn.microsoft.com/en-us/dotnet/core/tools/global-json) |
| 2 | `TargetFramework` and `TargetFrameworks` in a project file or `Directory.Build.props` | The .NET versions that the code is built for. The newest one is a minimum for the SDK. [Target frameworks](https://learn.microsoft.com/en-us/dotnet/standard/frameworks) |

`global.json` ranks higher because `dotnet` refuses to run with an SDK outside its range.

## Read the files

- `global.json` can contain comments, so the shared reader gained `read_jsonc`, which accepts `//` and `/* */`.
- A project file is data, but conditions and imports can change its values. A property with a `Condition`, on itself or its group, is skipped.
- `$(Name)` is followed through the same file. One defined elsewhere stays as written and produces a warning if no other framework is known.

## Formats

| Source | Supported | Recognized but unsupported |
| --- | --- | --- |
| `sdk.version` | `8.0.419`, `11.0.100-rc.1.26425.128` | Runtime versions such as `8.0.0`, unless `rollForward` allows a newer feature band |
| Frameworks | `net8.0`, `net8`, `netcoreapp3.1`, and platform names such as `net8.0-windows10.0.18362.0` | `$(Name)` from another file |

`netstandard2.0`, `net48`, and similar names do not say which SDK to use, so a project with only those gets `latest` without a warning.

`rollForward` sets the accepted range:

| `rollForward` | Accepted with `8.0.419` | Request |
| --- | --- | --- |
| `disable` | 8.0.419 only | `8.0.419` |
| Not set, `patch`, `latestPatch` | 8.0.419 up to 8.0.499 | `8.0.419` |
| `feature`, `minor`, `major` | 8.0.419 and newer in 8.0, in 8, or without limit | `8.0.419` |
| `latestFeature`, `latestMinor`, `latestMajor` | The same three ranges | `8.0` |

The `latest` policies ask for the newest SDK, and `8.0` gives the newest one in the line. `latestPatch` keeps the exact version, because Mise cannot select the newest patch of the 8.0.4xx band. A prerelease is always requested exactly.

## Request selection

Selection is offline.

| Evidence | Request |
| --- | --- |
| A project file without a version | `dotnet = "latest"` |
| `net8.0` | `dotnet = "8.0"` |
| `net6.0` in one project, `net9.0` in another | `dotnet = "9.0"` |
| `global.json` `10.0.401`, `net8.0` | `dotnet = "10.0.401"` |
| `global.json` `8.0.419`, `net9.0` | `dotnet = "8.0.419"`, with a warning that `net9.0` was set aside |
| `global.json` `8.0.419` in one project, `9.0.100` in another | A decision. An unattended run exits with status `2` |

## Trade-offs

- One SDK is installed. It builds older frameworks, but running a program or test for an older one needs that runtime as well.
- A framework that is no longer supported gets its own old SDK, because that is what the project declares. See the results below.
- A framework without a stable SDK yet needs a `global.json` that names the preview.
- Projects in samples and tests count, as they do for other tools.

## Alternatives considered

- **Request the newest SDK for every project.** It can build older frameworks, but it has no runtime for them, so their programs and tests do not start.
- **Install a runtime for each framework.** Mise supports this only with exact runtime versions, which project files do not state.
- **Let Mise read `global.json`.** This needs a Mise setting, and projects without that file would still need a rule.

## Implementation verification

Verified on 2026-12-31 in an uncommitted copy of the repository based on `0d356c51`, using the local project environment on Linux.

- The full suite ran 249 tests, with the Windows junction test skipped on Linux. All others passed. [.NET tests](../../tests/tools/test_dotnet.py) cover file reading, formats, `rollForward`, precedence, conflicts, and the generated `mise.toml` through the normal CLI.
- Repotainer generated setups for ten sample projects, and the Dev Containers CLI 0.93.0 built and started them. "Worked" means that the project compiled and that its program and xUnit test, where it has them, ran.

| Sample | Request | Installed SDK | Result |
| --- | --- | --- | --- |
| `global.json` `8.0.404` with a comment, `net8.0` | `8.0.404` | 8.0.404 | Worked |
| `net9.0` | `9.0` | 9.0.321 | Worked |
| `net6.0` | `6.0` | 6.0.428 | Worked |
| `netstandard2.0` library | `latest` | 11.0.101, the newest that day | Worked |
| F#, `net10.0` in `Directory.Build.props` | `10.0` | 10.0.405 | Worked |
| `global.json` `11.0.100-rc.3.26522.148` | The same | The same | Worked |
| `global.json` `10.0.100` with `latestFeature`, tests for `net8.0` and `net10.0` | `10.0` | 10.0.405 | The `net10.0` test passed. The `net8.0` test did not start, because its runtime is missing |
| `net5.0` | `5.0` | 5.0.408 | Installed, but stopped with "No usable version of libssl was found" |
| `netcoreapp3.1` | `3.1` | 3.1.426 | Installed, but stopped because it found no usable ICU package |
| All thirteen supported tools | `10.0` | 10.0.405 | The program ran. The first setup failed on a DNS error while downloading Go, and a second `mise install` in the same container installed it |

- Dry runs before and after the change gave the same output for the Repotainer repository. For the all-tools sample, only the .NET lines were added.
- Dry runs on the project files of the 16 repositories with .NET files in a public sample gave a version for 13 of them, matching what they declare, and `latest` for one that has only `netstandard2.0`. The other two have only older Windows project files and were left out. None had a conflict or an unreadable file. Two of the 13 declare `net5.0` or `netcoreapp3.1`.
- The website built, and the Supported tools page lists .NET.
- After the change was brought up to date with `f3ce8513`, the suite of 251 tests passed again with the same test skipped, and the dry runs on the 16 public repositories gave the same .NET requests. The containers were not repeated.

The containers were not opened in VS Code, and none of the public projects was built.
