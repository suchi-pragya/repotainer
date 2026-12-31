"""Values that a Maven `pom.xml` declares itself, without parent files, profiles, or command-line options."""

import re
from collections.abc import Iterator
from xml.etree.ElementTree import Element

from repotainer.detection.model import EntryReader, Evidence, Selector
from repotainer.scanning.inventory import InventoryEntry

POM = Selector(filename="pom.xml")

_REFERENCE = re.compile(r"\$\{([^${}]+)\}")
_REFERENCE_DEPTH = 5


def pom_property(entry: InventoryEntry, reader: EntryReader, name: str) -> Evidence | None:
    project = _project(entry, reader)
    return None if project is None else _evidence(entry, project, ("properties", name), _property(project, name))


def plugin_option(entry: InventoryEntry, reader: EntryReader, plugin: str, option: str) -> Evidence | None:
    """Extract an option from the plugin's own configuration, leaving out separate executions."""
    project = _project(entry, reader)
    if project is None:
        return None
    values = (_text(item.find(f"{{*}}configuration/{{*}}{option}")) for item in _plugins(project, plugin))
    return _evidence(entry, project, (plugin, option), next(filter(None, values), None))


def enforcer_rule(entry: InventoryEntry, reader: EntryReader, rule: str) -> Evidence | None:
    project = _project(entry, reader)
    if project is None:
        return None
    plugins = _plugins(project, "maven-enforcer-plugin")
    values = (_text(found) for item in plugins for found in item.iterfind(f".//{{*}}{rule}/{{*}}version"))
    return _evidence(entry, project, ("maven-enforcer-plugin", rule), next(filter(None, values), None))


def _project(entry: InventoryEntry, reader: EntryReader) -> Element | None:
    root = reader.read_xml(entry)
    return root if root is not None and root.tag.rpartition("}")[2] == "project" else None


def _plugins(project: Element, name: str) -> Iterator[Element]:
    # A plugin's own entry overrides the shared settings in pluginManagement.
    for path in ("{*}build/{*}plugins/{*}plugin", "{*}build/{*}pluginManagement/{*}plugins/{*}plugin"):
        for plugin in project.iterfind(path):
            if _text(plugin.find("{*}artifactId")) == name:
                yield plugin


def _text(element: Element | None) -> str | None:
    return ((element.text or "").strip() or None) if element is not None else None


def _property(project: Element, name: str) -> str | None:
    # Compare names in Python because a property name can contain characters that a path search treats as syntax.
    values = [
        _text(item)
        for item in project.iterfind("{*}properties/*")
        if isinstance(item.tag, str) and item.tag.rpartition("}")[2] == name
    ]
    return values[-1] if values else None


def _evidence(entry: InventoryEntry, project: Element, field: tuple[str, ...], value: str | None) -> Evidence | None:
    """Follow a `${name}` value through this file's properties. One defined elsewhere stays as written."""
    for _ in range(_REFERENCE_DEPTH):
        reference = _REFERENCE.fullmatch(value) if value else None
        target = _property(project, reference[1]) if reference else None
        if target is None:
            break
        value = target
    return Evidence(entry.relative_path, field, value) if value else None
