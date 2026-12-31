# pnpm tool rule

- **Date:** 2026-12-30
- **Status:** pnpm support was requested in conversation on 2026-12-30. The details below have not been reviewed separately, and no EGM review was held.
- **Implementation:** Implemented and [verified locally](#implementation-verification).

## Overview

Repotainer detects projects that use pnpm and requests pnpm from Mise, using the version the project declares. The rule uses the shared [tool version contract](tool-version-rules.md). It keeps no list of pnpm releases and does not check whether the requested pnpm works with the requested Node.js. If a declared version cannot be installed or used, the error is for the developer to fix. [Rule](../../src/repotainer/detection/rules/pnpm.py)

Installing project dependencies and npm versions are out of scope. Yarn has [its own rule](yarn-tool-rule.md).

## Evidence and precedence

A regular file named `pnpm-lock.yaml` or `pnpm-workspace.yaml` establishes pnpm presence. Repotainer does not open either file. The `package.json` fields below establish presence and can declare a version.

| Tier | Source | Extraction |
| --- | --- | --- |
| 1 | `devEngines.packageManager` | The `version` of entries named `pnpm`. The field can be an object or an array, read in the same way as [`devEngines.runtime`](nodejs-tool-rule.md#devenginesruntime-arrays). |
| 2 | `packageManager` | The version in `pnpm@<version>`. A hash after `+` is left out of the evidence. |
| 3 | `engines.pnpm` | A nonblank string. |

A `packageManager` value of `pnpm`, or a `devEngines.packageManager` entry without a version, establishes presence only. Fields that name another package manager are ignored.

The resolver intersects every supported declaration first and uses the tiers only if nothing satisfies all of them. `devEngines.packageManager` ranks first because pnpm ignores `packageManager` when both are set, and Mise also reads it first. `engines.pnpm` ranks last because it states which versions the project accepts, while the other two choose the version to run. pnpm still enforces `engines.pnpm`, so a project whose fields contradict each other can fail at `pnpm install`. [pnpm package.json](https://pnpm.io/package_json) · [Mise Node.js](https://mise.jdx.dev/lang/node.html)

## Formats

`packageManager` accepts one full version, such as `pnpm@9.15.0`. pnpm and Corepack require this form, so `pnpm@9` and `pnpm@^9.15.0` are invalid. Prereleases and `http` or `https` URLs are recognized but unsupported. The other two fields accept the same [npm ranges](nodejs-tool-rule.md#formats) as `engines.node`. Invalid and unsupported values each produce a warning, and the remaining declarations still count. [Corepack](https://github.com/nodejs/corepack)

The `lockfileVersion` in `pnpm-lock.yaml` is not used. Turning it into a pnpm version would need a table that someone has to update.

## Request selection

Selection is offline and looks only at the declared upper bound.

| Evidence | Request |
| --- | --- |
| `pnpm-lock.yaml` alone | `latest` |
| `packageManager` `pnpm@9.15.0` | `9.15.0` |
| `engines` `>=9` | `latest` |
| `engines` `^9.15.0` | `9` |
| `engines` `^9 \|\| ^10` | `10` |
| `engines` `>=9 <10.5` | `10.4` |
| `devEngines` `^10`, `packageManager` `pnpm@10.4.1` | `10.4.1` |
| `devEngines` `^11`, `packageManager` `pnpm@10.4.1` | `11`, with a warning that `packageManager` was set aside |

A range without an upper bound requests `latest`. Otherwise the request is the newest line or release below the bound. It is not checked against real releases, so `>=9 <40` gives `39` and the Mise install fails.

`validate_request` accepts `latest` and one to three numeric components.

## Trade-offs

- A lockfile without a declared version requests `latest`, which can be a newer major version than the one that wrote the lockfile. Declaring `packageManager` avoids this.
- A leftover `pnpm-lock.yaml` adds pnpm to a project that has moved to another package manager.
- Packages in one scan that pin different pnpm versions need a decision, and an unattended run exits with status `2`.

## Code shared with Node.js

Both rules read `devEngines` and `engines` through [`package_json.py`](../../src/repotainer/detection/rules/package_json.py). The pnpm rule reuses the npm range parser and intersection in `node_versions.py`, but not the Node.js release lines or aliases. The [Yarn rule](yarn-tool-rule.md#code-shared-with-pnpm) shares its `packageManager` reader, request selection, and request validation.

## Implementation verification

Verified on 2026-12-30 in the uncommitted working tree based on `3ae85cf0`, using the local project environment on Linux.

- The full suite ran 138 tests, with the Windows junction test skipped on Linux. All others passed. [pnpm tests](../../tests/tools/test_pnpm.py) cover extraction, formats, request selection, tier conflicts, and the generated `mise.toml` through the normal CLI.
- Dry runs on five projects, including this repository's `website/`, gave the expected requests for a lockfile alone, a pin with a hash, a range, and conflicting `devEngines` and `packageManager` fields.
- Mise 2026.12.16 installed and ran `pnpm@9.15.0` as `9.15.0` and `pnpm@10` as `10.34.10`.
- pnpm 12.31.0, run in a project with `packageManager` `pnpm@10.4.1` and `devEngines.packageManager` `11.5.0`, warned that `packageManager` is ignored and switched to 11.5.0.

No Dev Container was built, and the website was not built.
