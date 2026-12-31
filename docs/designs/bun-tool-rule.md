# Bun tool rule

- **Date:** 2026-12-31
- **Status:** Bun support was requested in conversation on 2026-12-31. The details below have not been reviewed separately, and no EGM review was held.
- **Implementation:** Implemented and [verified locally](#implementation-verification).

## Overview

Repotainer detects projects that use Bun and requests Bun from Mise, using the version the project declares. The rule uses the shared [tool version contract](tool-version-rules.md). It keeps no list of Bun releases and does not check whether the requested Bun works with the requested Node.js. [Rule](../../src/repotainer/detection/rules/bun.py)

`.tool-versions`, `.bumrc`, canary builds, and dependency installation are out of scope.

## Bun and Node.js

Bun is a runtime and a package manager in one program, so it is one tool with one version. Declarations for either role count towards that version.

Bun does not replace Node.js in the generated setup. A `package.json` still [adds Node.js](nodejs-tool-rule.md#evidence-and-precedence), even if the project names Bun as its runtime. Many command-line packages, such as `tsc` and `vite`, start with `#!/usr/bin/env node`, and `bun run` runs them with Node.js unless `--bun` is given. Repotainer cannot tell from the files whether a project needs this, and a missing Node.js would change which runtime those tools use. A project without a `package.json` or a Node.js version file gets Bun only. [Bun runtime](https://bun.com/docs/runtime#bun)

## Evidence and precedence

A regular file named `bun.lock`, `bun.lockb`, or `bunfig.toml` establishes Bun presence. Repotainer does not open these files. The sources below establish presence and can declare a version.

| Tier | Source | Extraction |
| --- | --- | --- |
| 1 | `devEngines.runtime` in `package.json` | The `version` of entries named `bun`, read in the same way as for [Node.js](nodejs-tool-rule.md#devenginesruntime-arrays). |
| 2 | `devEngines.packageManager` in `package.json` | The same, for the package manager field. |
| 3 | `packageManager` in `package.json` | The version in `bun@<version>`. A hash after `+` is left out of the evidence. |
| 4 | `.bun-version` | The first line that is not blank or a `#` comment. |
| 5 | `engines.bun` in `package.json` | The versions the project accepts. |

The resolver combines every supported declaration first and uses the tiers only if nothing satisfies all of them.

Bun itself reads none of these fields to choose its version, so the order follows the tools that install it. Mise reads tiers 1 to 3 in this order and prefers them to `.bun-version`. The official `setup-bun` action reads `packageManager` and then `engines.bun`, and uses `.bun-version` only when a workflow names it. `engines.bun` ranks last because it states what the project accepts, and Mise does not use it. [Mise Bun](https://mise.jdx.dev/lang/bun.html) · [setup-bun](https://github.com/oven-sh/setup-bun)

The `lockfileVersion` in `bun.lock` is not used. Turning it into a Bun version would need a table that someone has to update.

## Formats

| Source | Supported | Recognized but unsupported |
| --- | --- | --- |
| `packageManager`, `.bun-version` | A full or partial version, an [npm range](nodejs-tool-rule.md#formats), a release tag such as `bun-v1.2.3`, and `latest` | Prereleases, `canary`, and `http` or `https` URLs |
| `devEngines` and `engines` fields | npm ranges | Any range containing a prerelease |

`packageManager` is less strict here than for [pnpm](pnpm-tool-rule.md#formats) and Yarn, which require a full version. Corepack, which enforces that form, does not manage Bun, and both Mise and `setup-bun` accept `bun@1.2`.

`latest` accepts every version, so it agrees with any other declaration. Unsupported and invalid values each produce a warning, and the remaining declarations still count.

## Request selection

Selection works as it does for [pnpm](pnpm-tool-rule.md#request-selection): offline, and using only the declared upper bound.

| Evidence | Request |
| --- | --- |
| `bun.lock`, `bun.lockb`, or `bunfig.toml` alone | `latest` |
| `packageManager` `bun@1.2.23` | `1.2.23` |
| `.bun-version` `1.2` | `1.2` |
| `devEngines.runtime` `~1.3.0` | `1.3` |
| `engines` `>=1.1` | `latest` |
| `engines` `>=1.1`, `.bun-version` `1.2.3` | `1.2.3` |
| `packageManager` `bun@1.1.5`, `.bun-version` `1.2.3` | `1.1.5`, with a warning that `.bun-version` was set aside |

`validate_request` accepts `latest` and one to three numeric components.

## Trade-offs

- A Bun-only project with a `package.json` also gets Node.js, which makes its container larger. Removing the `node` line from `mise.toml` undoes this.
- `engines.bun` alone adds Bun, even in a library that only states which Bun versions it supports.
- A lockfile without a declared version requests `latest`, which can be newer than the Bun that wrote it. Bun 1.5.0 kept a `bun.lockb` from 1.1.45 in the binary format, but rewrote its contents during a plain `bun install`.
- Bun can also write a `yarn.lock`, which adds Yarn 1.
- Packages in one scan that pin different Bun versions need a decision, and an unattended run exits with status `2`.

## Shared code

The rule reads `package.json` through [`package_json.py`](../../src/repotainer/detection/rules/package_json.py). It takes the npm range parser from `node_versions.py`, and request selection and validation from `package_managers.py`, as pnpm and Yarn do.

## Implementation verification

Verified on 2026-12-31 in the uncommitted working tree based on `bf383716`, using the local project environment on Linux.

- The full suite ran 185 tests, with the Windows junction test skipped on Linux. All others passed. [Bun tests](../../tests/tools/test_bun.py) cover extraction, formats, request selection, precedence, and the generated `mise.toml` through the normal CLI.
- Repotainer generated setups for four sample projects, and the Dev Containers CLI 0.93.0 built and started each one with Docker 29.10.1. A `bun.lock` without a declared version gave Bun 1.5.0, the newest release that day. `packageManager` `bun@1.2.23` gave 1.2.23, `.bun-version` 1.1.45 with a `bun.lockb` gave 1.1.45, and `devEngines.runtime` `~1.3.0` gave 1.3.14. Each also had Node.js, in the line its `package.json` declared or the newest release.
- In each container, `bun install --frozen-lockfile`, a TypeScript build through `bun run`, and `bun test` passed, and the lockfile was unchanged.
- A sample that uses all nine supported tools built in a Dev Container, and each tool had the expected version.
- With Node.js installed, Bun 1.5.0 ran a package script that starts with `#!/usr/bin/env node` in Node.js, and in Bun when given `--bun`.
- Bun 1.5.0 and 1.2.23 installed without complaint in a project whose `packageManager`, `devEngines.runtime`, and `engines.bun` all named 1.1.5.
- Mise 2026.12.21 chose `package.json` over `.bun-version`, `devEngines.runtime` over `devEngines.packageManager`, and that over `packageManager`. It ignored `engines.bun`, and accepted `bun@1.2`.
- Dry runs confirmed the warnings for a `.bun-version` that disagrees with `packageManager` and for `canary`. Two packages that pin different versions stopped an unattended run with exit status `2`.
- Dry runs before and after the Bun change gave the same output for seven samples without Bun and for the Repotainer repository.
- The website built, and the Supported tools page lists Bun.

The containers were not opened in VS Code.
