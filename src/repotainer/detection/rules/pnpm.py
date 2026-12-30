import re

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
from repotainer.detection.rules.node_versions import NODE_VERSIONS, Constraint, parse_range
from repotainer.detection.rules.package_json import PACKAGE_JSON, dev_engine, engine
from repotainer.scanning.inventory import InventoryEntry

_EXACT = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?")
_REQUEST = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){0,2}")


def _pnpm_file(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
    return (("pnpm", Evidence(entry.relative_path)),)


def _package_manager(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    """Extract the version from `pnpm@<version>+<hash>`, leaving out the hash."""
    manifest = reader.read_json(entry)
    declared = manifest.get("packageManager") if manifest is not None else None
    if not isinstance(declared, str):
        return None
    name, _, version = declared.strip().partition("@")
    if name != "pnpm":
        return None
    return Evidence(entry.relative_path, ("packageManager",), version.partition("+")[0] or None)


def _dev_engines(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    return dev_engine(entry, reader, "packageManager", "pnpm")


def _engines(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    return engine(entry, reader, "pnpm")


def parse_package_manager(value: str) -> Constraint | ParseFailure:
    """Parse the exact version that `packageManager` requires."""
    if value.startswith(("https://", "http://")):
        return ParseFailure.UNSUPPORTED
    return parse_range(value) if _EXACT.fullmatch(value) else ParseFailure.INVALID


def validate_request(value: str) -> bool:
    return value == LATEST or _REQUEST.fullmatch(value) is not None


def _select(shared: Constraint, _: tuple[Constraint, ...]) -> str:
    """Request the newest allowed releases, using only the declared upper bound."""
    unbounded = parse_range("*")
    assert isinstance(unbounded, Constraint)
    end = shared.intervals[-1][1]
    if end == unbounded.intervals[-1][1]:
        return LATEST
    major, minor, patch = end
    if patch:
        return f"{major}.{minor}.{patch - 1}"
    return f"{major}.{minor - 1}" if minor else str(major - 1)


PNPM_TOOL = ToolDefinition(
    "pnpm",
    "pnpm",
    presence=(
        Rule(
            "pnpm-workflow",
            (Selector(filename="pnpm-lock.yaml"), Selector(filename="pnpm-workspace.yaml")),
            _pnpm_file,
        ),
    ),
    installation=InstallationPolicy(
        validate_request,
        (
            (VersionSource("dev-engines", PACKAGE_JSON, _dev_engines, parse_range),),
            (VersionSource("package-manager", PACKAGE_JSON, _package_manager, parse_package_manager),),
            (VersionSource("engines", PACKAGE_JSON, _engines, parse_range),),
        ),
        VersionOperations(NODE_VERSIONS.intersect, _select),
    ),
)
