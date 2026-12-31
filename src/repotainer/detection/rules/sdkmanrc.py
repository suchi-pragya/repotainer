from repotainer.detection.model import EntryReader, Evidence, Selector
from repotainer.scanning.inventory import InventoryEntry

SDKMANRC = Selector(filename=".sdkmanrc")


def candidate(entry: InventoryEntry, reader: EntryReader, name: str) -> Evidence | None:
    """Extract the version of one tool from its `name=version` line."""
    content = reader.read_text(entry)
    if content is None:
        return None
    for line in content.removeprefix("\ufeff").splitlines():
        key, _, value = line.partition("#")[0].partition("=")
        if key.strip() == name and value.strip():
            return Evidence(entry.relative_path, (name,), value.strip())
    return None
