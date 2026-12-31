import re

from repotainer.detection.model import (
    EntryReader,
    Evidence,
    InstallationPolicy,
    ParseFailure,
    Selector,
    ToolDefinition,
    VersionSource,
)
from repotainer.detection.rules.node_versions import Constraint, parse_range
from repotainer.detection.rules.package_json import PACKAGE_JSON, dev_engine, engine, package_manager
from repotainer.detection.rules.package_managers import (
    PACKAGE_MANAGER_VERSIONS,
    parse_package_manager,
    validate_request,
)
from repotainer.scanning.inventory import InventoryEntry

# One plain or quoted string on a top-level line, optionally followed by a comment.
_YARN_PATH = re.compile(
    r"""^yarnPath:[ \t]+(?:"([^"\\\n]+)"|'([^'\n]+)'|([^\s"'#&*!|>{\[][^\n]*?))[ \t]*(?:[ \t]#[^\n]*)?\r?$""",
    re.MULTILINE,
)
_RELEASE_FILE = re.compile(r"(?:.*[/\\])?yarn-([0-9]+\.[0-9]+\.[0-9]+)\.c?js")
_YARN_1_LOCKFILE = "yarn lockfile v1"


def _yarn_path(entry: InventoryEntry, reader: EntryReader) -> Evidence:
    text = reader.read_text(entry)
    match = _YARN_PATH.search(text.removeprefix("\ufeff")) if text is not None else None
    if match is None:
        return Evidence(entry.relative_path)
    return Evidence(entry.relative_path, ("yarnPath",), match[1] or match[2] or match[3])


def _package_manager(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    return package_manager(entry, reader, "yarn")


def _dev_engines(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    return dev_engine(entry, reader, "packageManager", "yarn")


def _engines(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    return engine(entry, reader, "yarn")


def _lockfile(entry: InventoryEntry, reader: EntryReader) -> Evidence:
    start = reader.read_start(entry)
    is_yarn_1 = start is not None and f"# {_YARN_1_LOCKFILE}" in start.splitlines()
    return Evidence(entry.relative_path, value=_YARN_1_LOCKFILE if is_yarn_1 else None)


def parse_yarn_path(value: str) -> Constraint | ParseFailure:
    """Parse the version in the file name of a stored Yarn release."""
    match = _RELEASE_FILE.fullmatch(value)
    return ParseFailure.UNSUPPORTED if match is None else parse_range(match[1])


def parse_lockfile(value: str) -> Constraint | ParseFailure:
    """Only Yarn 1 writes this lockfile format."""
    return parse_range("1") if value == _YARN_1_LOCKFILE else ParseFailure.INVALID


YARN_TOOL = ToolDefinition(
    "yarn",
    "Yarn",
    installation=InstallationPolicy(
        validate_request,
        (
            (VersionSource("yarn-path", Selector(filename=".yarnrc.yml"), _yarn_path, parse_yarn_path),),
            (VersionSource("package-manager", PACKAGE_JSON, _package_manager, parse_package_manager),),
            (VersionSource("dev-engines", PACKAGE_JSON, _dev_engines, parse_range),),
            (VersionSource("engines", PACKAGE_JSON, _engines, parse_range),),
            (VersionSource("lockfile", Selector(filename="yarn.lock"), _lockfile, parse_lockfile),),
        ),
        PACKAGE_MANAGER_VERSIONS,
    ),
)
