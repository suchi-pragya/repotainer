"""Extract version declarations that several tools share in `package.json`."""

from collections.abc import Mapping

from repotainer.detection.model import EntryReader, Evidence, Selector
from repotainer.scanning.inventory import InventoryEntry

PACKAGE_JSON = Selector(filename="package.json")


def package_manager(entry: InventoryEntry, reader: EntryReader, name: str) -> Evidence | None:
    """Extract the version from `<name>@<version>+<hash>`, leaving out the hash."""
    manifest = reader.read_json(entry)
    declared = manifest.get("packageManager") if manifest is not None else None
    if not isinstance(declared, str):
        return None
    declared_name, _, version = declared.strip().partition("@")
    if declared_name != name:
        return None
    return Evidence(entry.relative_path, ("packageManager",), version.partition("+")[0] or None)


def dev_engine(entry: InventoryEntry, reader: EntryReader, field: str, name: str) -> Evidence | None:
    """Extract a named `devEngines` entry, without a value if it accepts every version."""
    manifest = reader.read_json(entry)
    engines = manifest.get("devEngines") if manifest is not None else None
    declared = engines.get(field) if isinstance(engines, Mapping) else None
    candidates = declared if isinstance(declared, tuple) else (declared,)
    versions = [item.get("version") for item in candidates if isinstance(item, Mapping) and item.get("name") == name]
    if not versions:
        return None
    # npm accepts a tool that matches any entry. An entry without a version accepts every version.
    usable = [version for version in versions if isinstance(version, str) and version.strip()]
    value = " || ".join(usable) if len(usable) == len(versions) else None
    return Evidence(entry.relative_path, ("devEngines", field), value)


def engine(entry: InventoryEntry, reader: EntryReader, name: str) -> Evidence | None:
    manifest = reader.read_json(entry)
    engines = manifest.get("engines") if manifest is not None else None
    version = engines.get(name) if isinstance(engines, Mapping) else None
    if isinstance(version, str) and version.strip():
        return Evidence(entry.relative_path, ("engines", name), version)
    return None
