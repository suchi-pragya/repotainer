import re
from collections.abc import Mapping
from dataclasses import dataclass

from repotainer.detection.model import (
    LATEST,
    EntryReader,
    Evidence,
    InstallationPolicy,
    ParseFailure,
    Rule,
    Selector,
    ToolDefinition,
    VersionOperations,
    VersionSource,
)
from repotainer.detection.rules.msbuild import is_sdk_project, target_frameworks
from repotainer.scanning.inventory import InventoryEntry

GLOBAL_JSON = Selector(filename="global.json")
_PROJECTS = tuple(Selector(extension=extension) for extension in (".csproj", ".fsproj", ".vbproj"))

_NUMBER = r"(?:0|[1-9][0-9]{0,8})"
_SDK = rf"({_NUMBER})\.({_NUMBER})\.({_NUMBER})(-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+){{0,9}})?"
_LINE = re.compile(rf"{_NUMBER}\.{_NUMBER}")
_RELEASE = re.compile(_SDK)
_DECLARED = re.compile(rf"({_SDK})(?:, rollForward (\w+))?")
_POLICIES = frozenset({
    "disable",
    "patch",
    "feature",
    "minor",
    "major",
    "latestpatch",
    "latestfeature",
    "latestminor",
    "latestmajor",
})
_NEWEST = frozenset({"latestfeature", "latestminor", "latestmajor"})
# `net8` means `net8.0`, but `net48`, `net4.8`, and `net10` are the older .NET Framework.
_FRAMEWORK = re.compile(
    r"(?:net([5-9]|[1-9][0-9])\.([0-9])|netcoreapp([1-3])\.([0-9])|net([5-9]))(?:-[a-z]+[0-9.]*)?", re.IGNORECASE
)
_NO_SDK_VERSION = re.compile(
    r"netstandard[0-9.]+|net[1-4](?:[0-9]{0,2}|\.[0-9.]+)(?:-client)?|(?:uap|netnano)[0-9.]+", re.IGNORECASE
)

type Version = tuple[int, int, int]


@dataclass(frozen=True, slots=True)
class Constraint:
    """SDK versions from `minimum` up to but not including `limit`.

    `release` is the declared version at the minimum. `newest` asks for the newest patch over that release.
    """

    minimum: Version
    limit: Version | None = None
    release: str = ""
    newest: bool = False


def _project(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
    return (("dotnet", Evidence(entry.relative_path)),) if is_sdk_project(entry, reader) else ()


def _global_json(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
    # Other programs also use this name, for example for translations.
    content = reader.read_jsonc(entry) or {}
    known = any(isinstance(content.get(key), Mapping) for key in ("sdk", "msbuild-sdks"))
    return (("dotnet", Evidence(entry.relative_path)),) if known else ()


def _sdk_version(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    sdk = (reader.read_jsonc(entry) or {}).get("sdk")
    version = sdk.get("version") if isinstance(sdk, Mapping) else None
    if not isinstance(sdk, Mapping) or not isinstance(version, str) or not version.strip():
        return None
    policy = sdk.get("rollForward")
    value = version.strip() + (f", rollForward {policy}" if isinstance(policy, str) else "")
    return Evidence(entry.relative_path, ("sdk", "version"), value)


def _shared_frameworks(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    found = target_frameworks(entry, reader)
    # .NET Standard and .NET Framework do not say which SDK to use.
    if found is None or all(map(_NO_SDK_VERSION.fullmatch, (found.value or "").split(";"))):
        return None
    return found


def _project_frameworks(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    return _shared_frameworks(entry, reader) if is_sdk_project(entry, reader) else None


def parse_sdk_version(value: str) -> Constraint | ParseFailure:
    """Parse `sdk.version` with the range that `sdk.rollForward` accepts."""
    match = _DECLARED.fullmatch(value)
    policy = (match[6] or "patch").lower() if match else ""
    if match is None or policy not in _POLICIES:
        return ParseFailure.INVALID
    major, minor, patch = int(match[2]), int(match[3]), int(match[4])
    limits: dict[str, Version | None] = {
        "disable": (major, minor, patch + 1),
        # The hundreds digit of the last number is the feature band.
        "patch": (major, minor, (patch // 100 + 1) * 100),
        "feature": (major, minor + 1, 0),
        "minor": (major + 1, 0, 0),
        "major": None,
    }
    limit = limits[policy.removeprefix("latest")]
    # SDK numbers start at 100 from .NET Core 3.0 on. `8.0.0` is a runtime version, so it only names the line.
    is_runtime = major >= 3 and patch < 100
    if is_runtime and policy in {"disable", "patch", "latestpatch"}:
        return ParseFailure.UNSUPPORTED
    newest = is_runtime or (policy in _NEWEST and not match[5])
    return Constraint((major, minor, patch), limit, match[1], newest)


def parse_frameworks(value: str) -> Constraint | ParseFailure:
    """Parse a list of target frameworks. The newest one sets the lowest usable SDK."""
    items = value.split(";")
    matches = [match for item in items if (match := _FRAMEWORK.fullmatch(item))]
    versions = [(int(match[1] or match[3] or match[5]), int(match[2] or match[4] or 0), 0) for match in matches]
    if versions:
        return Constraint(max(versions))
    return ParseFailure.UNSUPPORTED if any("$(" in item for item in items) else ParseFailure.INVALID


def validate_request(value: str) -> bool:
    return value == LATEST or any(form.fullmatch(value) for form in (_LINE, _RELEASE))


def _intersect(constraints: tuple[Constraint, ...]) -> Constraint | None:
    minimum = max(item.minimum for item in constraints)
    limit = min((item.limit for item in constraints if item.limit), default=None)
    declared = [item for item in constraints if item.minimum == minimum and item.release]
    releases = {item.release for item in declared}
    if (limit is not None and minimum >= limit) or len(releases) > 1:
        return None
    return Constraint(minimum, limit, next(iter(releases), ""), all(item.newest for item in declared))


def _select(shared: Constraint, _: tuple[Constraint, ...]) -> str:
    major, minor, _patch = shared.minimum
    # Mise can select the newest SDK of a line such as 8.0, but not of a feature band inside it.
    whole_line = shared.limit is None or shared.limit >= (major, minor + 1, 0)
    return f"{major}.{minor}" if whole_line and shared.newest else shared.release or f"{major}.{minor}"


DOTNET_TOOL = ToolDefinition(
    "dotnet",
    ".NET",
    presence=(
        Rule("dotnet-project", _PROJECTS, _project),
        Rule("dotnet-global-json", (GLOBAL_JSON,), _global_json),
    ),
    installation=InstallationPolicy(
        validate_request,
        (
            (VersionSource("global-json", GLOBAL_JSON, _sdk_version, parse_sdk_version),),
            (
                *(
                    VersionSource(f"{selector.extension}-frameworks", selector, _project_frameworks, parse_frameworks)
                    for selector in _PROJECTS
                ),
                VersionSource(
                    "shared-frameworks",
                    Selector(filename="Directory.Build.props"),
                    _shared_frameworks,
                    parse_frameworks,
                ),
            ),
        ),
        VersionOperations(_intersect, _select),
    ),
)
