# Go tool rule

- **Date:** 2026-12-31
- **Status:** Go support was requested in conversation on 2026-12-30. The details below have not been reviewed separately, and no EGM review was held.
- **Implementation:** Implemented and [verified locally](#implementation-verification).

## Overview

Repotainer detects Go projects and requests Go from Mise, using the version the project declares. The rule uses the shared [tool version contract](tool-version-rules.md). It keeps no list of Go releases. [Rule](../../src/repotainer/detection/rules/go.py)

Installing module dependencies, Go command-line tools, `.tool-versions`, the `GOTOOLCHAIN` and `GOWORK` environment variables, and projects without a `go.mod` or `go.work` file are out of scope.

## Evidence and precedence

A regular file named `go.mod` or `go.work` establishes Go presence, even if it declares no version. A `.go-version` file establishes presence when it contains a version line, valid or not.

| Tier | Source | Meaning |
| --- | --- | --- |
| 1 | `go` line in `go.mod` or `go.work` | The oldest Go version that can be used. |
| 1 | `toolchain` line in `go.mod` or `go.work` | The oldest version the `go` command runs in that module or workspace. |
| 2 | `.go-version` | The version to install. |

The resolver combines every supported declaration first and uses the tiers only if nothing satisfies all of them. Tier 1 declarations are all minimums, so they never conflict with each other. The highest one wins, which is also how the `go` command chooses between the two lines. [Go toolchains](https://go.dev/doc/toolchain)

`.go-version` ranks second because the `go` command does not read it. If it names a version older than `go.mod` allows, Go downloads the newer toolchain or refuses to run, so installing the older version does not help.

## Extraction

Repotainer reads top-level `go` and `toolchain` lines and ignores `//` comments and the contents of parenthesized blocks. Text that Go would reject, such as a second `go` line, is kept so resolution reports it as invalid. `toolchain default` adds no constraint and is ignored. A leading byte order mark is ignored, as in other version files.

For `.go-version`, Repotainer uses the first word that is not in a `#` comment.

## Formats

| Source | Supported | Recognized but unsupported |
| --- | --- | --- |
| `go` line | `1.24`, `1.24.3` | Release candidates and betas, such as `1.24rc1` |
| `toolchain` line | `go1.24`, `go1.24.3` | Release candidates, betas, and custom names such as `go1.24.3-custom` |
| `.go-version` | `1`, `1.24`, `1.24.3`, each with an optional `v` | Release candidates, betas, a `go` prefix, `latest`, and `system` |

Unsupported and invalid values each produce a warning, and the remaining declarations still count. Mise does not list Go release candidates or betas, so they cannot be requested by default. [Mise Go](https://mise.jdx.dev/lang/go.html)

## Request selection

Selection is offline. If a `.go-version` is compatible, the request is that version. Otherwise it is the highest minimum, as written.

| Evidence | Request |
| --- | --- |
| `go.mod` without a version | `latest` |
| `go 1.24` | `1.24` |
| `go 1.24.3` | `1.24.3` |
| `go 1.24.0`, `toolchain go1.25.1` | `1.25.1` |
| `go 1.23.0` in one module, `go 1.24.2` in another | `1.24.2` |
| `go 1.24.3`, `.go-version` `1.24` | `1.24` |
| `go 1.24`, `.go-version` `1.25.1` | `1.25.1` |
| `go 1.24.0`, `.go-version` `1.23.4` | `1.24.0`, with a warning that `.go-version` was set aside |

Mise resolves `1.24` to the newest release in that line and `1.24.3` to exactly that release. A partial `.go-version` is assumed to reach the minimum, as with [Node.js lines](nodejs-tool-rule.md#request-selection).

Go orders the language version `1.24` before the release `1.24.0`. When both are declared, the request is `1.24.0`.

`validate_request` accepts `latest` and one to three numeric components.

### Why not request the newest Go

A minimum also allows newer releases, and Go keeps old code working on them. Requesting `latest` would still change the environment whenever Go releases a version. The declared version is what the `go` command itself selects when nothing newer is installed. Mise reads full versions from these files in the same way. Mise ignores a `go` line without a patch version, but Repotainer uses it because it is often the only version the project states.

## Trade-offs

- A module that supports old Go versions gets an old Go. A higher `toolchain` line or a `.go-version` file avoids this.
- `go 1.24.0` requests that first release without later fixes, because the project names it exactly.
- For Go 1.20 and earlier, Mise resolves `1.20` to the first release of the line, because that release is named `1.20`.
- A nested example or test module with a high `go` line raises the version for the whole scan. In a workspace, Go ignores the `toolchain` lines of the member modules, but Repotainer still counts them. Both can only make the request newer.
- Two `.go-version` files that disagree need a decision, and an unattended run exits with status `2`. If a `go.mod` or `go.work` also declares a version, that declaration is used instead, because it has priority.
- With its default settings, the installed `go` command can still download a newer toolchain when a module asks for one.

## Implementation verification

Verified on 2026-12-31 in the uncommitted working tree based on `14562feb`, using the local project environment on Linux.

- The full suite ran 158 tests, with the Windows junction test skipped on Linux. All others passed. [Go tests](../../tests/tools/test_go.py) cover extraction, formats, request selection, precedence, and the generated `mise.toml` through the normal CLI.
- Extraction was compared with `go mod edit -json` from Go 1.27.5 on 518 generated `go.mod` files. The values matched in all 169 files that Go accepts. In 24 of those, the rule reports `toolchain go1` as invalid because it names no usable version. Go rejects the other 349, and the rule reports all but three as invalid: a `go` block, a `go` line without a version, and a leading byte order mark.
- With versions newer than any release, the `go` command tried to download the higher of the `go` and `toolchain` lines. With `GOTOOLCHAIN=local`, it refused to run below the `go` line.
- Dry runs on six sample projects gave the expected requests for a `go` line, a `toolchain` line, a workspace, a newer `.go-version`, an older `.go-version`, and an unattended conflict.
- Mise 2026.12.21 resolved `1.24` to `1.24.13`, `1.24.3` to `1.24.3`, and `1.20` to `1.20`. In separate data directories, it installed `1.24` and ran a small program with it, and installed `1.25.1`.
- Repotainer generated setups for three sample modules, and the Dev Containers CLI 0.93.0 built and started each one with Docker 29.10.1. `go 1.24` gave Go 1.24.13, `toolchain go1.25.1` gave 1.25.1, and `.go-version` `1.25.3` over `go 1.24.0` gave 1.25.3. In each container, that Go downloaded a dependency, built and ran the program, and passed `go test` and `go vet` without fetching another toolchain.
- The website built, and the Supported tools page lists Go.

The containers were not opened in VS Code.
