from repotainer.detection.model import (
    EntryReader,
    Evidence,
    InstallationPolicy,
    Rule,
    Selector,
    ToolDefinition,
    VersionSource,
)
from repotainer.detection.rules.node_versions import parse_range
from repotainer.detection.rules.package_json import PACKAGE_JSON, dev_engine, engine, package_manager
from repotainer.detection.rules.package_managers import (
    PACKAGE_MANAGER_VERSIONS,
    parse_package_manager,
    validate_request,
)
from repotainer.scanning.inventory import InventoryEntry


def _pnpm_file(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
    return (("pnpm", Evidence(entry.relative_path)),)


def _package_manager(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    return package_manager(entry, reader, "pnpm")


def _dev_engines(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    return dev_engine(entry, reader, "packageManager", "pnpm")


def _engines(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    return engine(entry, reader, "pnpm")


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
        PACKAGE_MANAGER_VERSIONS,
    ),
)
