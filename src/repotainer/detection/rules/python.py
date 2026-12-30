from collections.abc import Mapping

from repotainer.detection.model import (
    EntryReader,
    Evidence,
    InstallationPolicy,
    Selector,
    ToolDefinition,
    VersionSource,
)
from repotainer.detection.rules.python_versions import (
    PYTHON_VERSIONS,
    parse_manifest,
    parse_pin,
    parse_poetry,
    validate_request,
)
from repotainer.scanning.inventory import InventoryEntry


def _version_file(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    content = reader.read_text(entry)
    if content is None:
        return None
    lines = filter(None, map(str.strip, content.removeprefix("\ufeff").splitlines()))
    version = next(lines, None)
    if version is not None and next(lines, None) is None:
        return Evidence(entry.relative_path, value=version)
    return None


def _manifest(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    manifest = reader.read_toml(entry)
    project = manifest.get("project") if manifest is not None else None
    if isinstance(project, Mapping):
        requirement = project.get("requires-python")
        if isinstance(requirement, str) and requirement.strip():
            return Evidence(entry.relative_path, ("project", "requires-python"), requirement)
    return None


def _poetry(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    value: object = reader.read_toml(entry)
    for key in ("tool", "poetry", "dependencies"):
        value = value.get(key) if isinstance(value, Mapping) else None
    requirement = value.get("python") if isinstance(value, Mapping) else None
    # "*" accepts every version, so it declares nothing to resolve.
    if isinstance(requirement, str) and requirement.strip() not in {"", "*"}:
        return Evidence(entry.relative_path, ("tool", "poetry", "dependencies", "python"), requirement)
    return None


PYTHON_TOOL = ToolDefinition(
    "python",
    "Python",
    presence_from=("uv", "poetry"),
    installation=InstallationPolicy(
        validate_request,
        (
            (
                VersionSource("requires-python", Selector(filename="pyproject.toml"), _manifest, parse_manifest),
                VersionSource("poetry-python", Selector(filename="pyproject.toml"), _poetry, parse_poetry),
            ),
            (VersionSource("version-file", Selector(filename=".python-version"), _version_file, parse_pin),),
        ),
        PYTHON_VERSIONS,
    ),
)
