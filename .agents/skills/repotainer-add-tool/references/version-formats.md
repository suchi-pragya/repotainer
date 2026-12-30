# Version formats and precedence

## Define a policy per tool

Read the version formats from what each source actually declares. An exact pin, an allowed range, a series, and a release channel have different meanings. Similar syntax across tools can still use different range operators, prerelease admission, or ordering. Reuse an existing version implementation when those semantics match.

- `VersionSource` pairs its local ID, selector, extractor, and parser. Parse the source's raw declaration into the tool's constraint type. Use `ParseFailure.INVALID` for malformed syntax and `ParseFailure.UNSUPPORTED` for a recognized valid form the policy does not implement.
- `VersionOperations.intersect` combines supported constraints and returns their intersection or `None` when it is empty. Keep a supported declaration that denotes an empty set as a constraint so it can participate in conflict handling.
- `VersionOperations.request` takes the intersection and retained declarations. Preserve a compatible exact pin where appropriate, otherwise choose a deterministic request that respects the intersection. Return `None` when the tool's request syntax cannot express a usable result. Keep version selection offline.
- `InstallationPolicy.validate_request` validates the request syntax for that tool and accepts `LATEST`. The shared writer independently validates and serializes the final tool table.

## Choose priority tiers

Place source groups in order from highest to lowest priority. Sources in one group tie, and every observation from a source has that source's rank regardless of nesting. Selector order and traversal order do not decide precedence.

The shared resolver warns about invalid or unsupported declarations and resolves the supported ones. It tries their full intersection before applying tiers. If the full intersection is empty, it tries the highest remaining tier and reports evidence set aside. A conflict with usable choices requires a decision even if it produces just one candidate. A detected installable tool with no usable request or choice falls back to `latest`. The CLI reports unattended conflicts with usable choices and exits with status 2 before scaffold inspection.

## Example with two version sources

Forge is fictional. The [inline inputs](verification.md#example-inputs) show `forge-versions` listing exact release alternatives separated by commas and `forge-pin` containing one exact release. Its policy gives the list higher priority if the two sources are disjoint. The shared resolver still preserves a compatible pin because it tries both sources together first.

The following example uses `extract_version_text` from [Rule patterns](rule-patterns.md#extract-version-evidence). It models finite sets of exact releases. A real range policy should represent intervals according to its ecosystem rather than inventing a finite set of available releases.

```python
import re

type Release = tuple[int, int, int]
type ForgeConstraint = frozenset[Release]

_FORGE_RELEASE = re.compile(r"(0|[1-9][0-9]*)[.](0|[1-9][0-9]*)[.](0|[1-9][0-9]*)")


def parse_forge_pin(value: str) -> ForgeConstraint | ParseFailure:
    match = _FORGE_RELEASE.fullmatch(value.strip())
    if match is None:
        return ParseFailure.INVALID
    try:
        major, minor, patch = map(int, match.groups())
    except ValueError:
        return ParseFailure.UNSUPPORTED
    return frozenset({(major, minor, patch)})


def parse_forge_releases(value: str) -> ForgeConstraint | ParseFailure:
    releases: set[Release] = set()
    for item in value.split(","):
        parsed = parse_forge_pin(item)
        if isinstance(parsed, ParseFailure):
            return parsed
        releases.update(parsed)
    return frozenset(releases)


def intersect_forge(constraints: tuple[ForgeConstraint, ...]) -> ForgeConstraint | None:
    if not constraints:
        return None
    shared = constraints[0].intersection(*constraints[1:])
    return shared or None


def request_forge(shared: ForgeConstraint, retained: tuple[ForgeConstraint, ...]) -> str:
    major, minor, patch = max(shared)
    return f"{major}.{minor}.{patch}"


def validate_forge_request(value: str) -> bool:
    return value == LATEST or _FORGE_RELEASE.fullmatch(value) is not None


FORGE = ToolDefinition(
    id="forge",
    label="Forge",
    presence_from=("forge-addon",),
    installation=InstallationPolicy(
        validate_request=validate_forge_request,
        tiers=(
            (
                VersionSource(
                    id="allowed-releases",
                    selector=Selector(filename="forge-versions"),
                    extract=extract_version_text,
                    parse=parse_forge_releases,
                ),
            ),
            (
                VersionSource(
                    id="pin",
                    selector=Selector(filename="forge-pin"),
                    extract=extract_version_text,
                    parse=parse_forge_pin,
                ),
            ),
        ),
        versions=VersionOperations(intersect=intersect_forge, request=request_forge),
    ),
)
```
