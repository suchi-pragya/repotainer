from repotainer.detection.model import (
    EntryReader,
    Evidence,
    InstallationPolicy,
    Rule,
    Selector,
    ToolDefinition,
    VersionSource,
)
from repotainer.detection.rules.node_versions import (
    NODE_VERSIONS,
    parse_node_version,
    parse_nvmrc,
    parse_range,
    validate_request,
)
from repotainer.detection.rules.package_json import PACKAGE_JSON, dev_engine, engine
from repotainer.scanning.inventory import InventoryEntry


def _package_json(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
    return (("node", Evidence(entry.relative_path)),)


def _nvmrc(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    """Extract the bare version line, or the first line that makes nvm reject the file."""
    content = reader.read_text(entry)
    if content is None:
        return None
    version = None
    keys = set()
    for raw in content.removeprefix("\ufeff").split("\n"):
        line = raw.partition("#")[0].strip()
        key, separator, _ = line.partition("=")
        key = key.strip()
        if not line:
            continue
        if separator and key:
            if key == "node" or key in keys:
                return Evidence(entry.relative_path, value=line)
            keys.add(key)
        elif version is None:
            version = line
        else:
            return Evidence(entry.relative_path, value=f"{version}\n{line}")
    return None if version is None else Evidence(entry.relative_path, value=version)


def _node_version(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    """Extract the first word, which is what nodenv reads."""
    content = reader.read_text(entry)
    words = content.removeprefix("\ufeff").split(maxsplit=1) if content is not None else []
    return Evidence(entry.relative_path, value=words[0]) if words else None


def _dev_engines(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    declared = dev_engine(entry, reader, "runtime", "node")
    # The file already establishes presence, so an entry that accepts every version adds nothing.
    return declared if declared is not None and declared.value is not None else None


def _engines(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    return engine(entry, reader, "node")


NODE_TOOL = ToolDefinition(
    "node",
    "Node.js",
    presence=(Rule("node-package-json", (PACKAGE_JSON,), _package_json),),
    installation=InstallationPolicy(
        validate_request,
        (
            (
                VersionSource("nvmrc", Selector(filename=".nvmrc"), _nvmrc, parse_nvmrc),
                VersionSource("node-version", Selector(filename=".node-version"), _node_version, parse_node_version),
                VersionSource("dev-engines", PACKAGE_JSON, _dev_engines, parse_range),
            ),
            (VersionSource("engines", PACKAGE_JSON, _engines, parse_range),),
        ),
        NODE_VERSIONS,
    ),
)
