# Tool version rules and evidence precedence

- **Author:** Suchi Pragya
- **Status:** Author-approved design
- **Date:** 2026-12-30
- **Implementation:** Implemented and [verified locally](#implementation-verification).

## Overview

Repotainer should let contributors add a development tool through its built-in rule. The rule should say what signals the tool's presence, which sources declare a version, which formats each source accepts, and which sources take precedence when their declarations conflict. The same resolution process should work across tools while respecting each tool's versioning scheme.

This design extends [Tool version resolution from repository evidence](tool-version-resolution.md) and [Built-in detection rules](built-in-detection-rules.md). It starts with Python, uv, and Poetry so the rule structure covers version declarations, installable tools with presence evidence alone, and detection without an installation request.

## The problem

Repotainer already collects evidence through built-in rules, but the Python rule does not show how its version evidence is resolved. The resolver recognizes Python's source files and assigns their priorities separately. The CLI and scaffold writer also contain separate checks for supported tools and requests. A contributor adding a tool must find and update several places beyond the rule. [Detector rules](../../src/repotainer/detection/rules/__init__.py) · [Resolver](../../src/repotainer/version_resolution.py) · [CLI](../../src/repotainer/commands/main.py) · [Scaffold writer](../../src/repotainer/scaffold.py)

The current Python resolver handles numeric releases but rejects a valid prerelease bound such as `>=3.15.0rc1,<3.16`. Other ecosystems use different version and range syntax. Treating every detected file as a version declaration, or treating every version-like string as the same format, can lead to an install request that the evidence does not support.

## Goals

- Let contributors add built-in tool support within the rules directory, including registration, and have the shared detector, resolver, CLI, and scaffold writer use that registration.
- Keep presence evidence distinct from version declarations. For example, `uv.lock` can signal that Python and uv are needed without supplying a version for either.
- Let each version source declare which formats it accepts. Extend the existing Python implementation to handle prerelease bounds and exact prerelease pins, including validation of the generated request.
- Preserve a compatible exact pin or resolve a shared range when supported declarations agree. When they conflict, resolve automatically if the highest-priority group can supply a common request, and report the evidence set aside.
- Give root and nested declarations from the same source type equal priority. For Python, `project.requires-python` takes precedence over `.python-version` when their supported declarations conflict.
- Warn about unusable declarations and resolve the remaining supported evidence, even when it comes from a lower tier. Distinguish an invalid value from a format Repotainer recognizes as valid but does not support.
- Offer usable choices when precedence leaves a conflict unresolved. Fall back to `latest` only when the applicable evidence yields no usable request or choice.

## Non-goals

- Add a new runtime, make Poetry installable, or expand the current set of detection indicators in this change.
- Introduce automatic discovery of rule modules or a parser for every ecosystem's version scheme. Each supported scheme can be added when a tool needs it.
- Use file nesting as an implicit precedence rule or change the selected scan boundary.

## Critical user journeys

### Keep a compatible pin

A developer scans a repository whose `pyproject.toml` requires `>=3.12,<3.13` and whose `.python-version` pins `3.12.8`. Repotainer recommends `3.12.8` without prompting because both declarations accept it.

### Resolve a conflict when the rule gives one source priority

A root `.python-version` pins `3.13.7` and `examples/legacy/pyproject.toml` requires `>=3.12,<3.13`. Repotainer recommends `3.12` and shows why it set the pin aside. If both declarations instead came from separate `pyproject.toml` files at the same priority, Repotainer would offer the usable choices without preferring the root file.

### Explain a fallback

A `.python-version` file contains `banana` and no other source supplies a version. Repotainer identifies the invalid value and requests `latest`. It explains that it could not determine a compatible version from the evidence.

### Keep a usable pin when another declaration is invalid

The root `pyproject.toml` declares `requires-python = "banana"` and `.python-version` pins `3.13.7`. Repotainer warns that the manifest value is invalid and that compatibility with it could not be established. It requests `3.13.7` from the supported pin without prompting.

## Technical plan

### Register detection and version policy together

Keep one explicit registry in [`detection/rules/__init__.py`](../../src/repotainer/detection/rules/__init__.py). Each tool module supplies a tool identifier, a nonblank display label, its presence detectors and evidence sharing, and an optional installation policy. The CLI uses the label in prompts and the identifier for policy lookup and generated configuration. The installation policy contains ordered tiers of version sources, the tool's version comparison and request selection logic, and request validation. All installable tools use `latest` as their fallback. Registry construction checks that each installable policy accepts it.

A version source identifies a selector, an extractor for the version field or file content, and the formats the source accepts. Tier order runs from highest to lowest priority. All observations from a source inherit its tier, and different source types can share a tier. Registry construction rejects duplicate tool IDs, duplicate source IDs within one tool, and a source assigned to more than one tier. Different tools can use the same local source ID.

The registry compiles version selectors and extractors into ordinary detection rules. Keep `detect(inventory, rules)` and the existing built-in rules export, with that export exposing the compiled built-in rules. Replace the old Python extraction path with the compiled rules so each source emits one observation per matching entry. The CLI's internal execution path accepts a registry instance and passes it to existing-config preview and scaffold planning. Tests can inject a registry at that boundary while invoking the normal CLI entry point.

| Rule module and display label | Presence evidence | Version sources and formats | Installation policy |
| --- | --- | --- | --- |
| [Python](../../src/repotainer/detection/rules/python.py) | `requirements.txt`, `setup.py`, extracted Python version declarations, and shared observations from uv and Poetry | Tier 1 uses the supported PEP 440 specifier syntax for `pyproject.toml` → `project.requires-python`, and [Poetry's syntax](#read-poetrys-python-constraint) for `tool.poetry.dependencies.python`. It also uses the PEP 440 subset for `python_requires` in [`setup.py`](plain-python-projects.md). Tier 2 uses exact releases, including supported prereleases, and numeric minor series from `.python-version`. | Resolve Python requests and fall back to `latest`. |
| [uv](../../src/repotainer/detection/rules/uv.py) | `uv.lock` | No version sources | Request `latest`. |
| [Poetry](../../src/repotainer/detection/rules/poetry.py) | The `tool.poetry` table in `pyproject.toml`, or `poetry.lock` | No version sources | Request `latest`. |

Poetry was detection-only when this design was first implemented. The lockfile indicator and the `latest` request were approved on 2026-12-30. The lockfile covers Poetry 2 projects whose manifest has only the standard `project` table. Repotainer never opens it.

`requirements.txt` and `setup.py` were added on 2026-12-31. [Plain Python projects](plain-python-projects.md) owns that decision.

The [Node.js tool rule](nodejs-tool-rule.md) was added later on this contract. Its design owns the Node.js sources, tiers, and request selection. The [pnpm tool rule](pnpm-tool-rule.md), the [Yarn tool rule](yarn-tool-rule.md), the [Bun tool rule](bun-tool-rule.md), the [Go tool rule](go-tool-rule.md), the [Rust tool rule](rust-tool-rule.md), the [Java and Maven tool rules](java-maven-tool-rule.md), the [Gradle tool rule](gradle-tool-rule.md), and the [.NET tool rule](dotnet-tool-rule.md) follow the same pattern.

### Pass source identity from detection to resolution

```mermaid
flowchart LR
    Rules[Built-in tool rules] --> Detection[Detection]
    Inventory[Selected scan inventory] --> Detection
    Detection -->|Evidence with source identity| Resolution[Version resolution]
    Rules -->|Source tiers and version operations| Resolution
    Resolution -->|Requests, choices, and diagnostics| CLI[CLI]
    CLI -->|Final requests| Scaffold[Mise scaffold]
    Rules -->|Request validation| Scaffold
```

Extend the [evidence model](../../src/repotainer/detection/model.py) with an optional pair of declaring tool ID and local source ID. Detection keeps the scan-relative path, field, raw value, and source pair on the observation, including when it shares that observation. A receiver can infer presence from a shared observation. Only the declaring tool can use it as a version constraint. The resolver considers version evidence only when the source pair names that tool and a source registered for it. It warns and omits an observation whose owner matches but whose source ID is unregistered. Evidence without a source pair contributes presence only.

Reuse the existing inventory traversal and matched-entry readers. Python and Poetry can still share a single parse of the same `pyproject.toml`. Include the source pair in evidence equality and use it as the last sort key when path, field, and raw value match. The resolver consumes the completed detection result in memory and never opens repository files.

Python extraction keeps the existing rules. A nonblank `project.requires-python` string or exactly one nonblank line in `.python-version` establishes Python presence and supplies a raw version declaration. A leading byte order mark in `.python-version` is ignored. If parsing later rejects that value, Python remains detected and resolution emits a warning. The `tool.poetry.dependencies.python` string is extracted the same way, except that `*` declares nothing. A missing field, blank or non-string requirement, or version file with zero or multiple nonblank lines yields no declaration and supplies no direct evidence of Python presence. File-read and TOML parse failures produce detection diagnostics and no declaration from the failed source. Other evidence, such as `uv.lock`, can still establish Python presence. [Current extraction behavior](repository-evidence-detection.md)

### Compare declarations and resolve by tier

`resolve_tool(tool_evidence, policy)` returns a recommendation or a conflict with diagnostics and source provenance. The policy parses each registered source's raw value into a constraint, an invalid result, or an unsupported result. The policy's intersection operation returns a compatible constraint or an empty set. Its request selector receives the intersection and the retained parsed declarations, including the information needed to preserve exact pins and determine prerelease admission. The shared resolver handles source order, diagnostics, and choices. Tools with the same version semantics can reuse the same operations.

1. Parse the version evidence for the detected tool. Keep the source and raw value for every diagnostic. Distinguish invalid syntax from valid syntax the tool rule does not yet support when the parser can establish that distinction. Warn about either and omit it from the intersection, regardless of its priority. Resolve from the supported evidence and explain that the result could not be checked against the omitted declaration. If no supported declarations remain, request `latest`. Presence-only detection can use `latest` directly.
2. Intersect all supported declarations, including any supported declaration whose constraint is itself empty. At either intersection step, if the result is nonempty, preserve a compatible exact pin or ask the tool to select a usable request from the overlap. If the overlap cannot be expressed as a usable Mise request, warn that the retained constraints agree but the tool cannot express the overlap, and use `latest`.
3. If the supported declarations have an empty intersection, retry with only the highest-priority supported tier and report the evidence set aside. A lower-tier pin may be discarded at this step even if it agrees with the retained tier, because the full set already conflicts.
4. If the retained tier still conflicts, derive at most one usable candidate per declaration and group identical requests. Keep the contributing paths and fields. Order evidence-derived choices by their earliest source path and field, using request text as the final tie-breaker. Place `latest` last in the interactive menu. If evidence already produced that candidate, show it once with its provenance. With no usable candidates, warn about the conflict and fall back to `latest`. With one or more candidates, require a decision. A single candidate still leaves an unresolved conflict.

### Handle Python prereleases within the Python rule

Keep the [existing stable numeric grammar](tool-version-resolution.md#offline-python-release-selection). For `.python-version`, also accept exact canonical prerelease pins consisting of `major.minor.patch` followed by `aN`, `bN`, or `rcN`, where `N` is the phase number. For `requires-python`, accept these operands with `>=`, `>`, `<=`, `<`, `==`, `!=`, and `~=`. Wildcards remain numeric. Report recognizable valid forms outside the supported subset as unsupported and malformed values as invalid. [PEP 440 version specifiers](https://packaging.python.org/en/latest/specifications/version-specifiers/)

Admit prerelease candidates when the retained declarations include an exact prerelease pin or a prerelease operand in a bound, equality, or compatible-release clause. A prerelease exclusion alone leaves the default admission rule in effect. Recompute admission after a precedence retry from only the retained declarations. Apply each declaration's matching semantics, including the exclusive upper-bound rule that `<3.15.0` excludes prereleases of `3.15.0`.

Preserve a compatible exact pin first. For stable-only evidence, use the existing numeric selection. Otherwise, choose the lowest final release admitted by the intersection. If the intersection admits no final release and prereleases are allowed, choose the lowest admitted prerelease. Emit an exact request in either case. Derive the candidate from interval boundaries after exclusions and check it against every retained declaration. If there is no usable candidate, explain why and use the existing fallback. Selection remains offline. Mise determines whether the requested release is installable on the target.

| Evidence | Expected request |
| --- | --- |
| `requires-python = ">=3.15.0rc1,<3.16"` | Exact `3.15.0`. |
| Same requirement with `.python-version` pinning `3.15.0rc1` | Keep `3.15.0rc1`. |
| Same requirement with `.python-version` pinning `3.13.7` | Report the conflict, retain the manifest, and request `3.15.0`. |
| `requires-python = ">=3.14,<3.16"` with `.python-version` pinning `3.15.0rc1` | Keep `3.15.0rc1`. The pin allows prereleases and satisfies both bounds. |
| `requires-python = "==3.15.0rc1"` | Exact `3.15.0rc1`, including in generated TOML. |
| `requires-python = ">=3.15.0rc1,<3.15.0rc3,!=3.15.0rc1"` | Exact `3.15.0rc2`. |
| `requires-python = ">=3.15.0rc1,<3.15.0"` | Explain that the final upper bound excludes these prereleases and fall back to `latest`. |

### Read Poetry's Python constraint

Older Poetry projects declare their Python range in `tool.poetry.dependencies.python` instead of `project.requires-python`. Support for reading it was requested on 2026-12-30. The Python rule registers it as the version source `poetry-python` in tier 1, because both fields state which versions the project supports. A project can set both. Poetry then requires its own range to lie within `requires-python`, and the existing intersection gives the narrower range. If the two conflict, neither outranks the other and the user must decide. [Poetry's Python setting](https://python-poetry.org/docs/pyproject/#dependencies-and-dependency-groups)

Only a string is read. Poetry's schema defines this field as a string, and Poetry 2.4.3 locks a `{version = "^3.11"}` table as `*`.

| Form | Meaning |
| --- | --- |
| `^3.11` | `>=3.11,<4.0` |
| `~3.11` and `~3.11.2` | `>=3.11,<3.12` and `>=3.11.2,<3.12` |
| `~3` | `>=3,<4` |
| `3.11` and `=3.11` | Exactly `3.11.0` |
| `3.11.*` | Any `3.11` release |
| `>=3.11,<3.13` and `>=3.11 <3.13` | Both clauses apply |
| `~3.9 \|\| ~3.11` and `~3.9 \| ~3.11` | Either alternative applies |

Other comparisons follow the supported `requires-python` subset, including its prerelease rules. `<>` is unsupported because Poetry reads it as equality. A few unusual forms that Poetry accepts are reported as invalid or unsupported, such as `~=3` and `^3.13rc1`.

The request follows the same selection as `requires-python`, so `^3.8` gives `3.8`. Repotainer does not check whether the requested tools work together. The newest Poetry needs Python 3.10 or later, so a project that resolves to an older Python fails when Mise installs Poetry, and the developer chooses compatible versions. This was decided on 2026-12-30 because compatibility rules between tools and releases could not be kept up to date.

### Bound Python intersection work

Parse each declaration once into interval boundaries, including boundaries introduced by exclusions. Sort the boundaries and sweep them in order to form disjoint allowed intervals and intersect the retained declarations. Process events at the same boundary together so inclusive and exclusive endpoints retain their meaning. Track how many declarations accept the current region so the sweep does not rescan every accumulated interval for each exclusion. For `n` generated boundaries, sorting and sweeping use `O(n log n)` time and `O(n)` memory. A precedence retry reuses the parsed constraints and recomputes prerelease admission from the retained declarations. Exercise the algorithm with many out-of-order exclusions in one manifest and across many manifests. Verify the result and the number of boundary visits after sorting, without relying on timing.

### Use the same registry through scaffold generation

The [CLI](../../src/repotainer/commands/main.py) sends detected tools with an installation policy to the shared resolver. Both stdin and stderr must be terminals to prompt. When they are, offer the usable conflict candidates and the explicit `latest` choice after destination inspection. Use the registered tool label for prompts.

When prompting is unavailable and at least one conflict candidate is usable, report the conflict and candidate requests with their contributing paths and fields to stderr, then exit with status `2` before inspecting scaffold destinations. The version decision takes precedence over any destination collision in this case. Dry-run and write invocations follow the same rule and produce no scaffold preview or writes. If the conflict has no usable candidates, the resolver supplies `latest` with a warning and scaffold handling can continue.

The registered policy validates the meaning of a request. Independently, the [scaffold writer](../../src/repotainer/scaffold.py) requires nonempty, single-line tool IDs and request strings free of control characters and rejects duplicate IDs before rendering. A shared writer helper serializes each accepted pair as exactly one TOML key and one basic string value. Use a bare key where TOML permits it and quote other keys. Escape quotes and backslashes in basic strings.

In the existing Mise preview, show a value only for a registered tool whose value is a string accepted by its policy and the shared display checks. List unknown tools and unrecognized requests by tool name with their values withheld. This withholds numeric-looking and `latest` values for unknown tools that the existing preview could display. Render names and recognized values literally.

## Alternatives considered

### Use detection selector order as precedence

Ordering `pyproject.toml` before `.python-version` would make the Python example easy to read and keep the order next to detection. The detector currently treats selectors as alternative ways to match an entry and runs the rule once per matching entry. A selector identifies `pyproject.toml`, while the version policy ranks the extracted `project.requires-python` field. With selector order alone, several version fields from one file would inherit the same rank and presence-only selectors would occupy positions in the version order. Ordered version-source tiers preserve one visible order while allowing ties and keeping the same selector available for detection. [Current detector](../../src/repotainer/detection/engine.py)

### Give root manifests higher priority

Preferring a root `pyproject.toml` would settle conflicts automatically in repositories where the root manifest governs the whole environment. It would also silently favor a root project over a nested project even when both belong to the selected scan and have incompatible requirements.

Giving root and nested manifests of the same source type equal priority reflects that a single scan covers both projects. A scan of the nested directory can still produce a recommendation based on that directory's own evidence.

### Prompt at every version conflict

Prompting at the first empty intersection would expose every conflict directly to the user. It would also ask users to make routine decisions that a tool's explicit source order already settles, and unattended runs would have fewer opportunities to derive a request from the repository.

Applying the tool's precedence automatically avoids asking the user to repeat a decision already encoded in the rule. Repotainer asks when an equally ranked conflict leaves usable choices and explains which evidence was set aside when precedence settles the conflict.

### Use Python's packaging library as the common version engine

PyPA's library would give Python a maintained implementation of PEP 440, including prerelease comparisons. It does not implement other ecosystems' range syntax, such as npm's `^` and `||` expressions. Adopting it as the common engine would still require separate version operations for those sources. [PyPA version specifiers](https://packaging.pypa.io/en/stable/specifiers.html) · [npm range syntax](https://docs.npmjs.com/cli/v6/using-npm/semver/)

The shared resolver needs to support multiple version schemes. For this refactor, the Python rule extends the existing implementation for the formats in scope, and the shared resolver delegates version comparison to each tool's rule.

### Prompt when no usable request can be derived

A prompt could let a user enter an explicit version when all declared values are invalid or unsupported. It would add a separate input path and ask the user to enter a version without a repository-derived choice.

When the tool is detected and no usable candidates remain, Repotainer warns and requests `latest` so generation can continue.

### Fall back when a higher-priority declaration is invalid or unsupported

The current resolver warns and requests `latest` when it cannot interpret an extracted declaration in the highest-priority tier. This avoids presenting a lower-priority pin as authoritative. It also discards a usable repository request, and the fallback can still choose a version outside the omitted constraint.

The proposed resolver warns about the invalid or unsupported declaration and uses the remaining supported evidence. It requests `latest` if that evidence yields no usable request or choice.

### Continue unattended generation with `latest` when choices exist

The previous design let an unattended invocation warn and generate a `latest` request when it encountered a conflict, so callers still received a scaffold to inspect or edit. The current design requires a decision whenever the conflict has usable choices. Stopping with status `2` makes the required decision visible before a preview or write and avoids silently replacing evidence-derived candidates with the fallback. Dry runs use the same decision path as writes. [Previous unattended policy](tool-version-resolution.md#stop-generation-when-an-unattended-conflict-cannot-be-resolved)

## Detailed implementation plan

Complete the three [implementation checkpoints](#implementation-checkpoints) in order, with the full test suite passing at each. The following tasks identify the affected files and their final contracts. The checkpoint table says when to change each behavior and its tests.

1. **Define the rule and evidence contracts.** Modify [`src/repotainer/detection/model.py`](../../src/repotainer/detection/model.py) to add an optional declaring tool and local source ID pair to evidence and describe tool definitions, version sources, and installation policies. Include a required nonblank display label in the tool definition. Define the source parser, intersection operation, and request selector with the inputs and outcomes in [the resolution contract](#compare-declarations-and-resolve-by-tier). Keep parsed constraints specific to the tool's version scheme and keep the existing detection rule interface usable for callers that only collect evidence.
2. **Register the built-in tools.** Modify [`src/repotainer/detection/rules/__init__.py`](../../src/repotainer/detection/rules/__init__.py) to assemble the definitions and derive the detection rules and installation-policy lookup from them. Validate source assignments and require every installable policy to accept the shared `latest` request. Modify [`src/repotainer/detection/__init__.py`](../../src/repotainer/detection/__init__.py) to expose the registry alongside the existing detection entry point. Modify [`src/repotainer/detection/rules/python.py`](../../src/repotainer/detection/rules/python.py) to define `project.requires-python` in the first tier and `.python-version` in the second, and keep sharing presence from uv and Poetry. Modify [`src/repotainer/detection/rules/uv.py`](../../src/repotainer/detection/rules/uv.py) to register its presence rule and `latest`-only installation policy. Modify [`src/repotainer/detection/rules/poetry.py`](../../src/repotainer/detection/rules/poetry.py) to register detection and presence sharing with no installation policy.
3. **Carry source identity through the detector.** Compile version sources to the existing selector and evaluator path in the registry. Retire the duplicate Python extraction path in its rule module and modify [`src/repotainer/detection/engine.py`](../../src/repotainer/detection/engine.py) to preserve the source pair through sharing, equality, and output ordering. Retain the existing reader lifetime, including one parse of a `pyproject.toml` read by both Python and Poetry. Keep reader failures in detection diagnostics and existing extraction omissions absent.
4. **Move version ordering and request generation into the Python rule.** Create `src/repotainer/detection/rules/python_versions.py` for the current numeric interval logic in the first checkpoint. Extend it in the second checkpoint with the supported formats and prerelease admission in [the Python policy](#handle-python-prereleases-within-the-python-rule) and the [bounded interval sweep](#bound-python-intersection-work). Order by numeric release components, then prerelease phase and phase number, with the final release after its prereleases. Recompute admission after a tier retry. Preserve compatible pins, select an exact candidate from the prerelease-sensitive intersection after exclusions, and recheck it against every retained declaration. Assert the requests in the Python policy table, including the empty intersection and fallback.
5. **Make resolution independent of the tool name.** Modify [`src/repotainer/version_resolution.py`](../../src/repotainer/version_resolution.py) to accept a registered policy with each tool's evidence. Match version evidence by owner and local source ID. Remove Python filename and field checks, numeric priorities, and the static installable-tool list. Implement the [tier and choice flow](#compare-declarations-and-resolve-by-tier) in one place, including provenance, request text as the final choice tie-breaker, and the no-candidate fallback. Warn about unusable declarations and resolve the supported declarations regardless of the unusable values' tiers.
6. **Connect the CLI and scaffold to the registry.** Modify [`src/repotainer/commands/main.py`](../../src/repotainer/commands/main.py) to accept a registry at the internal execution boundary, look up detected tools' policies, use registered display labels, and pass the same registry through to preview and scaffold planning. Require terminals on stdin and stderr to prompt. In the final checkpoint, report unattended conflicts with usable choices to stderr and exit before destination inspection. Use the same decision path for dry runs and writes. Modify [`src/repotainer/scaffold.py`](../../src/repotainer/scaffold.py) to use policy validation for request semantics and independent writer validation and serialization for TOML. In the final checkpoint, withhold existing values for unknown tools or unrecognized requests as specified in [the scaffold contract](#use-the-same-registry-through-scaffold-generation).
7. **Cover the behavior at each boundary.** Modify [`tests/detection/`](../../tests/detection/) for qualified source identity, registration validation, presence and extraction outcomes, sharing with colliding source IDs, and the one-parse regression. Modify [`tests/generation/test_version_resolution.py`](../../tests/generation/test_version_resolution.py) for agreement, disjoint tiers, equal-priority conflicts, unusable evidence, all prerelease selection cases, bounded interval intersection, and tied provenance from reversed inputs. Modify [`tests/cli/`](../../tests/cli/) for prompts, unattended outcomes and error ordering, dry-run parity, the existing-config preview, and a test-only registration that passes through the normal CLI entry point to `mise.toml`. Modify [`tests/generation/test_scaffold.py`](../../tests/generation/test_scaffold.py) for exact TOML round-tripping, writer rejection even with a permissive validator, duplicate IDs, and prerelease output.
8. **Update the affected designs after implementation.** Modify [docs/designs/built-in-detection-rules.md](built-in-detection-rules.md), [docs/designs/repository-evidence-detection.md](repository-evidence-detection.md), [docs/designs/repository-inspection.md](repository-inspection.md), and [docs/designs/tool-version-resolution.md](tool-version-resolution.md) to link to the new rule contract and identify behavior superseded by this design. Update [docs/designs/tool-version-rules.md](tool-version-rules.md) and [docs/designs/SITEMAP.md](SITEMAP.md) with implementation and verification results tied to the tested source state. Preserve the historical verification records in their owning designs. Check local links and referenced headings in each updated document.

### Implementation checkpoints

| Checkpoint | Files and changes | Passing expectations |
| --- | --- | --- |
| 1. Registry refactor | Add contracts and compile rules in tasks 1–3. Move stable Python operations into `src/repotainer/detection/rules/python_versions.py`. Adapt `src/repotainer/version_resolution.py`, `src/repotainer/commands/main.py`, and `src/repotainer/scaffold.py` to the registry and add shared TOML serialization. Update `tests/test_detection.py`, `tests/test_version_resolution.py`, `tests/test_repository.py`, and `tests/test_scaffold.py` for the new interfaces. | Existing Python, uv, and Poetry outcomes still pass, including the current high-tier warning and `latest` fallback, unattended generation with `latest`, and existing-config preview recognition. The test-only registry tool reaches `mise.toml` through the normal CLI, and writer round-trip and rejection tests pass. |
| 2. Python version handling | Extend `src/repotainer/detection/rules/python.py` and `src/repotainer/detection/rules/python_versions.py` for prerelease formats, exact request selection, and the bounded sweep. Update `tests/test_version_resolution.py`, `tests/test_repository.py`, and `tests/test_scaffold.py` with the new Python cases. | Stable cases still pass. Prerelease outcomes, exact TOML requests, and many-exclusion tests pass. Replace the old unsupported-RC fixture with a valid format that remains unsupported, such as a development-release bound. |
| 3. Resolution and preview behavior | Update `src/repotainer/version_resolution.py`, `src/repotainer/commands/main.py`, and `src/repotainer/scaffold.py` with the agreed warning, fallback, prompting, and preview rules. Update `tests/test_version_resolution.py`, `tests/test_repository.py`, and `tests/test_scaffold.py` alongside those behavior changes. Update the design files listed in task 8. | Invalid higher-tier values warn and leave a usable pin in place. Unattended conflicts with choices report them and exit `2` before destination inspection. No-choice conflicts use `latest`. The preview withholds values for unknown tools. |

### Verification plan

| Case | Expected evidence in tests |
| --- | --- |
| Compatible pin and manifest | Keep `3.12.8` under `>=3.12,<3.13` without a prompt. |
| Conflict settled by precedence | A nested `project.requires-python` can set aside an incompatible root `.python-version`. The diagnostic reports both paths. |
| Highest tier still conflicts | Root and nested manifests produce choices ordered by their source paths. Reversing input observation order gives the same choices. In unattended dry-run and write invocations, show candidate values and source paths and fields on stderr and exit `2` before destination inspection, including when the scaffold destination is blocked. Produce no scaffold preview or writes. |
| Overlap without a usable request | Use same-tier requirements `>=3.12,<3.13,!=3.12.4` and `>=3.12.2,<3.13` with a lower-tier `3.13.7` pin. After the retry, the retained intersection has a hole and no finite patch maximum. Warn that it cannot be expressed as a usable request and use `latest`. |
| Single choice, no choices, and repeated `latest` | Same-tier requirements `>=3.12,<3.12` and `==3.13.7` leave one candidate and still require a decision. A terminal prompt offers `3.13.7` and explicit `latest`. If no candidates remain, warn and proceed with `latest`. If evidence yields `latest` alongside other candidates, show it once, last, with its provenance. |
| Full intersection is empty even though every pair overlaps | Put `>=3.12.0,<=3.12.1` in `a/pyproject.toml`, `>=3.12.1,<=3.12.3` in `b/pyproject.toml`, and `>=3.12.0,<=3.12.2,!=3.12.1` in `c/pyproject.toml`. The pairs `a` and `b`, `a` and `c`, and `b` and `c` intersect at `3.12.1`, `3.12.0`, and `3.12.2` respectively. Assert an unresolved conflict with choices `3.12.1`, `3.12.3`, and `3.12.2` in path order, each with its contributing manifest. |
| Invalid or unsupported declaration | An invalid-only pin warns and falls back to `latest`. An invalid or unsupported declaration in either tier produces a warning and allows a supported declaration in the other tier to supply the request. Use syntactically valid TOML containing `requires-python = "banana"` and a `.python-version` pin of `3.13.7`. Assert a warning for the invalid version declaration and a request of `3.13.7`. |
| Python prerelease selection | Assert membership and the exact request or fallback for every case in [the Python policy](#handle-python-prereleases-within-the-python-rule), including the standalone range, the tier retry, the compatible explicit pin, the excluded candidate, and the final upper bound. An exact `==3.15.0rc1` survives into the generated preview and parsed `mise.toml`. |
| Qualified evidence and deterministic choices | Two tools with the same local source ID share an observation. The receiver gains presence and the declaring tool alone resolves the version. Reverse registration and observation order and assert identical evidence and choices, including distinct requests with the same source path and field. |
| Registry-only extension | Add a test fixture whose selector, version source, and request validator are supplied only by its registered definition. Assert that the rendered request reaches the writer without a tool-specific branch. |
| Registry validation | Reject a blank display label and an installable policy that fails to validate `latest`. |
| Interval work | Exercise many out-of-order exclusions in one manifest and constraints across many manifests. Verify the expected intersection and one visit per sorted boundary in each sweep. |
| Writer and existing-config preview | Round-trip a policy-accepted key and request that need quoting or escaping with `tomllib` and assert exact tool-table equality. Reject control characters and duplicate tool IDs even if a policy accepts them. List unknown tool names with values withheld, including numeric and `latest` values, and display accepted values for registered tools literally. |
| Presence and extraction | Direct extracted declarations detect Python even if their values fail version parsing. A missing or omitted declaration alone produces no Python evidence. Read and TOML failures produce detection diagnostics. `uv.lock` still generates uv and Python requests, and a `tool.poetry` table or `poetry.lock` generates Poetry and Python requests. |

Run `uv run python -m unittest discover -s tests` at each checkpoint and require a passing suite before continuing. Run `ruff check .`, `ruff format --check .`, `ty check`, and `rumdl check AGENTS.md README.md docs` per the [development checks](../development.md#checks). Verify local links and referenced headings, assert generated TOML by parsing its tool table, and use terminal and nonterminal fixtures for prompt behavior.

## Implementation verification

Verified on 2026-12-30 in the working tree based on `f272458d`, using Python 3.14.10 from the local project environment. The registry checkpoint ran 94 tests and the prerelease checkpoint ran 97. The final suite ran 107 tests, with the Windows junction test skipped on Linux at each checkpoint. All other tests passed.

The final suite covers the test-only tool registration through generated `mise.toml`, shared source ownership, stable and prerelease request selection, bounded intersection work, unattended conflicts before destination inspection, and TOML round-tripping. A separate comparison of 3,000 generated stable numeric cases matched the previous resolver's requests and choices. Ruff lint and formatting, `ty check`, Markdown lint, and local link and heading checks passed. No Dev Container or Mise installation was run.

The Poetry lockfile indicator and `latest` request were added later on 2026-12-30. The full suite ran 125 tests, with the Windows junction test skipped on Linux, and all others passed. Dry runs on projects created with Poetry 2.4.3 requested Poetry for a manifest with only a `project` table plus `poetry.lock`, for a `tool.poetry` table, and for a lockfile alone. Mise 2026.12.22 lists `poetry` in its registry. A local run then installed Poetry 2.5.4 and Python 3.12.16 through Mise from the requests Repotainer proposed for a sample project.

Poetry's Python constraint was added later on 2026-12-30. The full suite ran 130 tests, with the Windows junction test skipped on Linux, and all others passed. The parser was compared with Poetry 2.4.3 on 20,000 generated constraints, checking which of 220 final releases each one allows. The 12,943 constraints that both accept gave identical results. About 2,500 constraints that Poetry accepts were reported as invalid or unsupported, mainly prerelease, local, and four-part versions. About 1,000 that Poetry rejects were accepted, mainly those with a wildcard after `~=` or a repeated wildcard. In separate Mise 2026.12.16 installs on Linux with the Python version set by hand, Poetry 2.5.4 installed on Python 3.10.22 but failed to install on Python 3.9.25, and Mise rejected Python 3.8.20 for lacking GitHub artifact attestations before attempting Poetry.

*Drafted with EGM*
