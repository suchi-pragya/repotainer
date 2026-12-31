from repotainer.detection.model import (
    LATEST,
    EntryReader,
    Evidence,
    InstallationPolicy,
    ParseFailure,
    Rule,
    Selector,
    ToolDefinition,
    VersionSource,
)
from repotainer.detection.rules.node_versions import Constraint, parse_range
from repotainer.detection.rules.package_json import PACKAGE_JSON, dev_engine, engine, package_manager
from repotainer.detection.rules.package_managers import PACKAGE_MANAGER_VERSIONS, validate_request
from repotainer.scanning.inventory import InventoryEntry


def _bun_file(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
    return (("bun", Evidence(entry.relative_path)),)


def _runtime(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    return dev_engine(entry, reader, "runtime", "bun")


def _dev_engines(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    return dev_engine(entry, reader, "packageManager", "bun")


def _package_manager(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    return package_manager(entry, reader, "bun")


def _version_file(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    """Extract the first line that is not blank or a comment."""
    content = reader.read_text(entry)
    if content is None:
        return None
    lines = (line.partition("#")[0].strip() for line in content.removeprefix("\ufeff").splitlines())
    version = next(filter(None, lines), None)
    return Evidence(entry.relative_path, value=version) if version else None


def _engines(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    return engine(entry, reader, "bun")


def parse_version(value: str) -> Constraint | ParseFailure:
    """Parse a version or range, a release tag such as `bun-v1.2.3`, or `latest`."""
    if value == "canary" or value.startswith(("https://", "http://")):
        return ParseFailure.UNSUPPORTED
    if value == LATEST:
        return parse_range("*")
    return parse_range(value.removeprefix("bun-") if value.startswith("bun-v") else value)


BUN_TOOL = ToolDefinition(
    "bun",
    "Bun",
    presence=(
        Rule(
            "bun-project",
            (Selector(filename="bun.lock"), Selector(filename="bun.lockb"), Selector(filename="bunfig.toml")),
            _bun_file,
        ),
    ),
    installation=InstallationPolicy(
        validate_request,
        (
            (VersionSource("runtime", PACKAGE_JSON, _runtime, parse_range),),
            (VersionSource("dev-engines", PACKAGE_JSON, _dev_engines, parse_range),),
            (VersionSource("package-manager", PACKAGE_JSON, _package_manager, parse_version),),
            (VersionSource("version-file", Selector(filename=".bun-version"), _version_file, parse_version),),
            (VersionSource("engines", PACKAGE_JSON, _engines, parse_range),),
        ),
        PACKAGE_MANAGER_VERSIONS,
    ),
)
