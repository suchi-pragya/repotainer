"""Values from Java `.properties` files, such as the ones that build tool wrappers use."""

import re

from repotainer.detection.model import EntryReader, Evidence
from repotainer.scanning.inventory import InventoryEntry


def property_value(entry: InventoryEntry, reader: EntryReader, name: str) -> str | None:
    """Return the last value set for a property, up to its first space."""
    text = reader.read_text(entry)
    if text is None:
        return None
    pattern = rf"^[ \t]*{re.escape(name)}[ \t]*[=:][ \t]*(\S+)"
    values = re.findall(pattern, text.removeprefix("\ufeff"), re.MULTILINE)
    return values[-1].replace("\\", "") if values else None


def wrapper_distribution(entry: InventoryEntry, reader: EntryReader) -> Evidence:
    """Extract the name of the file that a wrapper downloads."""
    url = property_value(entry, reader, "distributionUrl") or ""
    # Keep only the file name, because the URL can contain a password and evidence is printed.
    name = url.partition("?")[0].rpartition("/")[2]
    return Evidence(entry.relative_path, ("distributionUrl",), name) if name else Evidence(entry.relative_path)
