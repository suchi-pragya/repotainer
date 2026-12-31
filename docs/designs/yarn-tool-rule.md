# Yarn tool rule

- **Date:** 2026-12-31
- **Status:** Yarn support was requested in conversation on 2026-12-31. The details below have not been reviewed separately, and no EGM review was held.
- **Implementation:** Implemented and [verified locally](#implementation-verification).

## Overview

Repotainer detects projects that use Yarn and requests Yarn from Mise, using the version the project declares. The rule uses the shared [tool version contract](tool-version-rules.md). It keeps no list of Yarn releases and does not check whether the requested Yarn works with the requested Node.js. [Rule](../../src/repotainer/detection/rules/yarn.py)

Corepack, Yarn Switch, the older `.yarnrc` file, the `packageManagerMigration` field, plugins, and dependency installation are out of scope.

## Evidence and precedence

A regular file named `yarn.lock` or `.yarnrc.yml` establishes Yarn presence, even if it declares no version or cannot be read. The `package.json` fields below establish presence and can declare a version.

| Tier | Source | Meaning |
| --- | --- | --- |
| 1 | `yarnPath` in `.yarnrc.yml` | A Yarn release stored in the project, such as `.yarn/releases/yarn-4.5.0.cjs`. |
| 2 | `packageManager` in `package.json` | The version in `yarn@<version>`. A hash after `+` is left out of the evidence. |
| 3 | `devEngines.packageManager` in `package.json` | The `version` of entries named `yarn`, read in the same way as for [pnpm](pnpm-tool-rule.md#evidence-and-precedence). |
| 4 | `engines.yarn` in `package.json` | The versions the project accepts. |
| 5 | The `# yarn lockfile v1` comment in `yarn.lock` | The project uses Yarn 1. |

The resolver combines every supported declaration first and uses the tiers only if nothing satisfies all of them.

`yarnPath` ranks first because it decides which Yarn runs. Every Yarn version tested hands over to the stored release, even when `packageManager` names another version. `packageManager` ranks above `devEngines.packageManager`, the reverse of pnpm and Mise, because Yarn documents and writes `packageManager`, and Corepack reads `devEngines` for a version only when `packageManager` is missing. [Yarn manifest](https://yarnpkg.com/configuration/manifest) · [Corepack](https://github.com/nodejs/corepack)

### Why the lockfile counts

Many Yarn 1 projects declare no version. Requesting `latest` for them gives Yarn 4, which rewrites the lockfile in a new format and adds a `.yarnrc.yml` file on the first install. With `--immutable`, the install fails instead. The comment identifies Yarn 1 without a table of releases, because only Yarn 1 writes it. It ranks last because a leftover lockfile should not override an explicit version.

The lockfile of newer Yarn versions is not used. It has a format number that would need a table to turn into a Yarn version.

## Extraction

`yarnPath` is read from a top-level line, with or without quotes and a trailing comment. This avoids a YAML dependency for one string. A value written in another YAML form is not read, and the file then establishes presence only.

Large lockfiles can exceed the [1 MiB read limit](repository-evidence-detection.md#reader-boundary-and-limits), and the comment is on the second line. The entry reader therefore gains `read_start`, which returns up to the first 1 KiB of a file under the same path checks and diagnostics.

## Formats

| Source | Supported | Recognized but unsupported |
| --- | --- | --- |
| `yarnPath` | A file named `yarn-<version>` with the extension `.cjs` or `.js` and a full version | Any other path, such as `yarn-berry.cjs`, and prereleases |
| `packageManager` | One full version, such as `yarn@4.5.0` | Prereleases and `http` or `https` URLs |
| `devEngines.packageManager`, `engines.yarn` | The same [npm ranges](nodejs-tool-rule.md#formats) as `engines.node` | Any range containing a prerelease |

Unsupported and invalid values each produce a warning, and the remaining declarations still count.

## Request selection

Selection works as it does for [pnpm](pnpm-tool-rule.md#request-selection): offline, and using only the declared upper bound.

| Evidence | Request |
| --- | --- |
| `yarn.lock` from Yarn 2 or later, or `.yarnrc.yml` without `yarnPath` | `latest` |
| `yarn.lock` from Yarn 1 | `1` |
| `yarn.lock` from Yarn 1, `engines` `>=1.22` | `1` |
| `packageManager` `yarn@4.5.0` | `4.5.0` |
| `engines` `^3 \|\| ^4` | `4` |
| `yarnPath` 4.2.2, `packageManager` `yarn@4.5.0` | `4.2.2`, with a warning that `packageManager` was set aside |
| `packageManager` `yarn@4.5.0`, `yarn.lock` from Yarn 1 | `4.5.0`, with a warning that the lockfile was set aside |

Mise resolves `1` to the newest Yarn 1 release and `latest` to the newest stable release. It installs Yarn 1 and newer versions under the same name, `yarn`. Mise does not use Corepack, which Node.js no longer includes from version 25. [Mise Node.js](https://mise.jdx.dev/lang/node.html#package-managers)

`validate_request` accepts `latest` and one to three numeric components.

## Trade-offs

- A project on a Yarn 6 release candidate gets `latest` with a warning, because prereleases are unsupported.
- `engines.yarn` alone adds Yarn, even in a project that uses it only to reject Yarn.
- A leftover `yarn.lock` adds Yarn to a project that has moved to another package manager.
- One Yarn version applies to the whole container. Packages that pin different versions need a decision, and an unattended run exits with status `2`. A package with its own `yarnPath` still runs its stored release.

## Code shared with pnpm

Both rules read `packageManager` through [`package_json.py`](../../src/repotainer/detection/rules/package_json.py). The exact-version parser, request selection, and request validation that the pnpm rule introduced move to `package_managers.py`, which both rules use.

## Implementation verification

Verified on 2026-12-31 in the uncommitted working tree based on `184528fc`, using the local project environment on Linux.

- The full suite ran 176 tests, with the Windows junction test skipped on Linux. All others passed. [Yarn tests](../../tests/tools/test_yarn.py) cover extraction, formats, request selection, precedence, and the generated `mise.toml` through the normal CLI.
- Repotainer generated setups for four sample projects, and the Dev Containers CLI 0.93.0 built and started each one with Docker 29.10.1. A Yarn 1 lockfile without a pin gave Yarn 1.22.22, `packageManager` `yarn@4.5.0` gave 4.5.0, and a stored 3.8.7 release gave 3.8.7. A project without a declared version gave 4.19.0, the newest stable release that day. Each had the Node.js line its `package.json` declared, or the newest release if it declared none.
- In each container, `yarn install` with a frozen lockfile, a TypeScript build, and a test passed, and `yarn.lock` was unchanged. The 3.8.7 sample used Plug'n'Play and the others used `node_modules`.
- A sample that uses all eight supported tools built in a fresh Dev Container, and each tool ran with the expected version. An earlier attempt failed during setup because a DNS lookup failed while Mise was downloading Python.
- Yarn 1.22.22, 3.8.7, 4.5.0, and 4.19.0 each ran the stored 4.2.2 release in a project whose `yarnPath` named it, although `packageManager` named 4.5.0.
- Yarn 4.19.0 rewrote a Yarn 1 lockfile and added a `.yarnrc.yml` file, and `yarn install --immutable` failed on it. Yarn 1.22.22 refused a project whose `packageManager` named 4.5.0, and enforced `engines.yarn`. Yarn 4.19.0 ignored `engines.yarn` and `devEngines`.
- Dry runs confirmed the warnings for a `yarnPath` that disagrees with `packageManager`, a leftover Yarn 1 lockfile, and a Yarn 6 release candidate. Two packages that pin different versions stopped an unattended run with exit status `2`.
- Dry runs before and after the Yarn change gave the same output for 14 samples without Yarn and for the Repotainer repository.
- Mise 2026.12.21 resolved `1` to 1.22.22, `3` to 3.8.7, `4.5` to 4.5.3, and `latest` to 4.19.0. It listed Yarn 6 only as release candidates.
- The website built, and the Supported tools page lists Yarn.

The containers were not opened in VS Code.
