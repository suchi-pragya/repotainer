from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal, Protocol
from xml.etree.ElementTree import Element

from repotainer.scanning.inventory import InventoryEntry

type RelativePath = tuple[str, ...]
type EntryKind = Literal["file", "directory"]
type TomlValue = str | bool | int | float | date | datetime | time | Mapping[str, TomlValue] | tuple[TomlValue, ...]
type JsonValue = str | bool | int | float | None | Mapping[str, JsonValue] | tuple[JsonValue, ...]

LATEST = "latest"


def is_path_component(value: str) -> bool:
    path = Path(value)
    return not path.anchor and path.parts == (value,) and value != ".." and "\0" not in value


@dataclass(frozen=True, slots=True)
class Selector:
    path: RelativePath | None = None
    filename: str | None = None
    directory_name: str | None = None
    extension: str | None = None
    kind: EntryKind | None = None


@dataclass(frozen=True, slots=True)
class Evidence:
    path: RelativePath
    field: tuple[str, ...] | None = None
    value: str | None = None
    source: tuple[str, str] | None = None


@dataclass(frozen=True, slots=True)
class ToolEvidence:
    tool: str
    evidence: tuple[Evidence, ...]


@dataclass(frozen=True, slots=True)
class Diagnostic:
    path: RelativePath
    reader: str
    reason: str


@dataclass(frozen=True, slots=True)
class DetectionResult:
    tools: tuple[ToolEvidence, ...]
    diagnostics: tuple[Diagnostic, ...]


class EntryReader(Protocol):
    def read_text(self, entry: InventoryEntry) -> str | None: ...
    def read_start(self, entry: InventoryEntry) -> str | None: ...
    def read_toml(self, entry: InventoryEntry) -> Mapping[str, TomlValue] | None: ...
    def read_json(self, entry: InventoryEntry) -> Mapping[str, JsonValue] | None: ...
    def read_jsonc(self, entry: InventoryEntry) -> Mapping[str, JsonValue] | None: ...
    def read_xml(self, entry: InventoryEntry) -> Element | None: ...


type Evaluator = Callable[[InventoryEntry, EntryReader], Iterable[tuple[str, Evidence]]]


@dataclass(frozen=True, slots=True)
class EvidenceSharing:
    receiver: str
    sources: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Rule:
    id: str
    selectors: tuple[Selector, ...]
    evaluate: Evaluator
    evidence_sharing: EvidenceSharing | None = None


class ParseFailure(StrEnum):
    INVALID = "invalid"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True, slots=True)
class VersionSource[Constraint]:
    id: str
    selector: Selector
    extract: Callable[[InventoryEntry, EntryReader], Evidence | None]
    parse: Callable[[str], Constraint | ParseFailure]


@dataclass(frozen=True, slots=True)
class VersionOperations[Constraint]:
    intersect: Callable[[tuple[Constraint, ...]], Constraint | None]
    request: Callable[[Constraint, tuple[Constraint, ...]], str | None]


@dataclass(frozen=True, slots=True)
class InstallationPolicy[Constraint]:
    validate_request: Callable[[str], bool]
    tiers: tuple[tuple[VersionSource[Constraint], ...], ...] = ()
    versions: VersionOperations[Constraint] | None = None


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    id: str
    label: str
    presence: tuple[Rule, ...] = ()
    presence_from: tuple[str, ...] = ()
    # Each policy owns its constraint type. The registry only dispatches to it.
    installation: InstallationPolicy[Any] | None = None
