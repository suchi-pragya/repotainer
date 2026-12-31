"""Values that an MSBuild project file declares itself, without imported files or command-line options."""

from collections.abc import Iterator
from xml.etree.ElementTree import Element

from repotainer.detection.model import EntryReader, Evidence
from repotainer.scanning.inventory import InventoryEntry

_SETTINGS = ("TargetFramework", "TargetFrameworks")


def is_sdk_project(entry: InventoryEntry, reader: EntryReader) -> bool:
    """Tell projects for the .NET SDK from older ones, which need Visual Studio. An unreadable file counts."""
    root = reader.read_xml(entry)
    if root is None:
        return True
    if _name(root) != "project":
        return False
    return "Sdk" in root.attrib or any(_name(item) == "sdk" or "Sdk" in item.attrib for item in root)


def target_frameworks(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    """Extract every framework set without a condition. A `$(Name)` set in another file stays as written."""
    root = reader.read_xml(entry)
    if root is None or _name(root) != "project":
        return None
    fields = [name for name in _SETTINGS if any(_values(root, name))]
    pending = [item for name in fields for item in _items(root, name)]
    # Each reference is followed once, so a loop ends and repeated references cannot grow the value.
    followed = {f"$({name})".lower() for name in fields}
    found: set[str] = set()
    while pending:
        item = pending.pop()
        reference = item.lower()
        if reference in followed:
            continue
        values = _items(root, item[2:-1]) if item.startswith("$(") and item.endswith(")") else []
        if values:
            followed.add(reference)
            pending.extend(values)
        else:
            found.add(item)
    return Evidence(entry.relative_path, (fields[0],), ";".join(sorted(found))) if found else None


def _items(root: Element, name: str) -> list[str]:
    return [item.strip() for value in _values(root, name) for item in value.split(";") if item.strip()]


def _values(root: Element, name: str) -> Iterator[str]:
    """Yield the values of a property, whose name MSBuild compares without case."""
    for group in root:
        if _name(group) == "propertygroup" and "Condition" not in group.attrib:
            for item in group:
                if _name(item) == name.lower() and "Condition" not in item.attrib and (item.text or "").strip():
                    yield item.text or ""


def _name(element: Element) -> str:
    # Older files put every element in a namespace. Comments have no text name.
    return element.tag.rpartition("}")[2].lower() if isinstance(element.tag, str) else ""
