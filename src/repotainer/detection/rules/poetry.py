from collections.abc import Mapping

from repotainer.detection.model import LATEST, EntryReader, Evidence, InstallationPolicy, Rule, Selector, ToolDefinition
from repotainer.scanning.inventory import InventoryEntry


def _poetry_workflow(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
    manifest = reader.read_toml(entry)
    if manifest is None:
        return ()
    tool = manifest.get("tool")
    if isinstance(tool, Mapping) and isinstance(tool.get("poetry"), Mapping):
        return (("poetry", Evidence(entry.relative_path, field=("tool", "poetry"))),)
    return ()


def _poetry_lock(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
    return (("poetry", Evidence(entry.relative_path)),)


POETRY_RULE = Rule("poetry-workflow", (Selector(filename="pyproject.toml"),), _poetry_workflow)
POETRY_LOCK_RULE = Rule("poetry-lock", (Selector(filename="poetry.lock"),), _poetry_lock)
POETRY_TOOL = ToolDefinition(
    "poetry",
    "Poetry",
    (POETRY_RULE, POETRY_LOCK_RULE),
    installation=InstallationPolicy(lambda value: value == LATEST),
)
