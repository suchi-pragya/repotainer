# Node.js tool rule

- **Date:** 2026-12-30
- **Status:** Agreed by Rajesh in conversation on 2026-12-30. No EGM review was held.
- **Implementation:** Implemented and [verified locally](#implementation-verification).

## Overview

Repotainer detects Node.js from `package.json`, `.nvmrc`, and `.node-version`, and requests a version from Mise that fits the declarations it can read. The rule uses the shared [tool version contract](tool-version-rules.md). The resolver, CLI, and writer have no Node.js branches. [Rule](../../src/repotainer/detection/rules/node.py) · [Version operations](../../src/repotainer/detection/rules/node_versions.py)

Volta, `.tool-versions`, Dockerfiles, CI files, package manager installation, and dependency installation are out of scope.

## Evidence and precedence

A regular file named `package.json` establishes Node.js presence, even if it declares no version or cannot be parsed. A valid or invalid version line in `.nvmrc` or `.node-version` also establishes presence.

| Tier | Source | Extraction |
| --- | --- | --- |
| 1 | `.nvmrc` | The one bare line left after removing `#` comments, blank lines, and `key=value` lines. If nvm would reject the file because of a second bare line, a repeated key, or a `node` key, the offending text is kept so resolution reports it as invalid. |
| 1 | `.node-version` | The first word, as nodenv reads it. A leading byte order mark is ignored, as in `.nvmrc`. |
| 1 | `package.json` → `devEngines.runtime` | The `version` of entries named `node`. The field can be an object or an array. |
| 2 | `package.json` → `engines.node` | A nonblank string. |

The resolver intersects every supported declaration first and uses the tiers only if nothing satisfies all of them. A nested file has the same rank as a root file. Conflicting tier 1 declarations need a decision, and so do conflicting `engines.node` fields when tier 1 has no usable declaration.

This order is the reverse of Python's, which ranks the manifest first. npm treats `engines` as advisory unless `engine-strict` is set, and Mise does not read `engines.node` because it describes the versions a package supports. The tier 1 sources state which version developers should run. [npm package.json](https://docs.npmjs.com/cli/v11/configuring-npm/package-json) · [Mise Node.js](https://mise.jdx.dev/lang/node.html)

### `devEngines.runtime` arrays

npm accepts a runtime that matches any array entry. Repotainer therefore joins the versions of all entries named `node` with `||`. An entry named `node` without a version accepts every version, so the field then supplies no declaration. Mise reads only the first array entry, so it can miss a Node.js entry that Repotainer finds later in the array. [npm check](https://github.com/npm/npm-install-checks/blob/main/lib/dev-engines.js)

## Formats

| Source | Supported | Recognized but unsupported |
| --- | --- | --- |
| Both version files | `22`, `22.11`, `22.11.0`, each with an optional `v` | Prereleases, build metadata, `system`, `iojs`, `stable`, `unstable`, `latest`, and a `node-` prefix |
| `.nvmrc` | `node`, `lts/*`, and the LTS names from `lts/argon` to `lts/lithium` | `lts/-1` and other lowercase LTS names |
| `.node-version` | Numeric versions only | `node` and every `lts/` form |
| `package.json` fields | npm ranges: `^`, `~`, comparisons, partial versions, `x` and `*`, hyphen ranges, AND, and `\|\|` | Any range containing a prerelease |

Unsupported and invalid values each produce a warning, and the remaining declarations still count. nvm requires lowercase LTS names, so `lts/Jod` is invalid. nodenv itself expects a full version in `.node-version`. Partial versions are accepted because fnm and Mise read them. [nvm](https://github.com/nvm-sh/nvm/blob/master/nvm.sh) · [nodenv](https://github.com/nodenv/nodenv/blob/main/libexec/nodenv-version-file-read) · [fnm](https://github.com/Schniz/fnm/blob/master/src/user_version.rs)

Ranges follow [node-semver](https://github.com/npm/node-semver), including partial operands: `<=22` means below `23.0.0`, `>22` means `23.0.0` and up, and `^0.12.3` stays below `0.13.0`. Build metadata in a range is ignored. Because prerelease ranges are unsupported, constraints cover final releases only.

## Request selection

Selection is offline and uses the first rule that applies.

1. Request a moving alias if the declarations agree on one.
2. Keep a single exact version, such as `22.11.0`.
3. Request `lts` if the constraint allows every release from the LTS floor up.
4. Request the newest allowed LTS line, then the newest allowed line of any other kind, among released lines. The 0.x line comes last. Node.js never released 1.x to 3.x, so a range limited to those has no request and falls back to `latest`.
5. Request the earliest allowed line after the newest one known.

The LTS floor is `26.15.1`, the release Mise resolved `lts` to on 2026-12-30. `lts` only moves forward, so the floor stays true as it ages. Ranges that start above it, such as `>=28`, request a numbered line until the constant is updated. Update it together with the LTS name table and the table of newest releases.

A line request such as `22` lets Mise choose the newest release in that line. If an upper bound cuts through the line, the request stops below it: `<22.12` gives `22.11`, and `<=22.11.0` gives `22.11.0`. A lower bound inside a line does not narrow the request. `^22.12` gives `22`, which assumes that the line has reached the version the project asks for.

An upper bound can also lie past every release in its line. Stopping below `<=22.99.99` would request `22.99.99`, which does not exist and cannot be installed. A table records the newest release in each line on 2026-12-30. If the request would be newer than that release, the rule requests the line instead, so `<=22.99.99` gives `22` and `<24.50` gives `24`. A range that starts after the newest known release, such as `>=24.50 <24.60`, keeps its narrow request because the line would not satisfy it.

The table does not cover gaps between older releases. `<22.11.3` gives `22.11.2`, although `22.11.0` is the only `22.11` release.

| Evidence | Request |
| --- | --- |
| `package.json` alone | `latest` |
| `engines` `>=18` | `lts` |
| `engines` `^20 \|\| ^22` | `22` |
| `engines` `>=20`, `.nvmrc` `22.11.0` | `22.11.0` |
| `engines` `^22.12`, `.nvmrc` `22` | `22` |
| `engines` `>=22`, `.nvmrc` `20.11.0` | `20.11.0`, with a warning that `engines` was set aside |
| `engines` `>=18 <40` | `26` |
| `engines` `>=18 <=22.99.99` | `22` |

### Moving aliases

`.nvmrc` `lts/*` requests `lts` and `node` requests `latest`. Both can name any release from the LTS floor up. An alias agrees with another constraint only when that constraint allows every such release, so `lts/*` agrees with `>=20`. It does not agree with `^26`, which `lts` will leave, or with `>=28`, which `lts` is not known to have reached. The resolver reports these cases as conflicts and applies the tiers. Two different aliases also conflict.

A named line such as `lts/jod` is the whole `22` line and requests `22`. It can match early `22` releases that predate LTS status.

`validate_request` accepts `latest`, `lts`, and one to three numeric components.

## Read JSON declarations

`EntryReader.read_json` follows the [reader boundary](repository-evidence-detection.md#reader-boundary-and-limits) used for TOML. All rules for one `package.json` share one bounded read and one parse, and receive read-only mappings and tuples. A leading byte order mark is ignored, as npm does. Malformed JSON, `NaN` and infinities, and input beyond the parser's nesting or integer limits produce `invalid-json`. A valid document that is not an object produces `expected-object`.

## Trade-offs

- Bun-only projects also have a `package.json`, so they get Node.js too.
- An old nested `.nvmrc` can override the root's `engines.node`. The warning names both files, and a scan of a narrower directory avoids it.
- `lts` and `latest` move, so two containers built at different times can get different releases. A pin in `.nvmrc` avoids this.
- A line requested because its bound lies past the newest known release can later pass that bound. For example, `<24.50` requests `24`, which would leave the range if `24.50.0` were released.
- Monorepos whose packages declare incompatible `engines.node` ranges need a decision, and an unattended run exits with status `2`.
- From Node.js 27, every line becomes LTS. The rule prefers even lines only among the releases known today. It requests the earliest allowed later line because newer ones may not exist yet. [Node.js release schedule](https://github.com/nodejs/Release)

## Implementation verification

Verified on 2026-12-30 in the uncommitted working tree based on `8fe3d697`, using the local project environment on Linux.

- The full suite ran 122 tests, with the Windows junction test skipped on Linux. All others passed. [Node.js tests](../../tests/test_node.py) cover extraction, JSON failures, range membership, request selection, tier conflicts, and the generated `mise.toml` through the normal CLI.
- The range parser was compared with node-semver 7.8.6 on about 80,000 generated ranges, checking validity and membership across 1,521 releases. No range that both accept differed in membership. The remaining differences were 23 unusual forms: prerelease or build suffixes on the right of a hyphen range that has a space after `v` or `=`, text joined to `*`, and a caret on JavaScript's largest safe integer.
- `mise latest` 2026.12.16 resolved `lts` to `26.15.1`, `22` to `22.24.0`, `22.11` and `22.11.0` to `22.11.0`, and `latest` to `26.15.1`.
- Dry runs on six sample projects gave the expected requests for `package.json` alone, `>=18`, `^20 || ^22`, a compatible pin, a pin that sets `engines` aside, and an unattended tier 1 conflict.

Those checks did not install a Node.js version or build a Dev Container.

The handling of bounds past the newest release was added later on 2026-12-30. The full suite passed again, and dry runs gave `22` for `>=18 <=22.99.99` and `24` for `>=20 <24.50`. Mise 2026.12.22 installed both, as `22.24.0` and `24.24.0`. No Dev Container was built.
