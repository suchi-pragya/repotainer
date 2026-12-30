import re
from dataclasses import dataclass

from repotainer.detection.model import (
    LATEST,
    EntryReader,
    Evidence,
    InstallationPolicy,
    ParseFailure,
    Rule,
    Selector,
    ToolDefinition,
    VersionOperations,
    VersionSource,
)
from repotainer.scanning.inventory import InventoryEntry

GO_MOD = Selector(filename="go.mod")
GO_WORK = Selector(filename="go.work")

_NUMBER = r"(?:0|[1-9][0-9]{0,8})"
_REQUEST = re.compile(rf"{_NUMBER}(?:\.{_NUMBER}){{0,2}}")
_MINIMUM = re.compile(rf"[1-9][0-9]{{0,8}}\.{_NUMBER}(?:\.{_NUMBER})?")
_PRERELEASE = rf"{_NUMBER}\.{_NUMBER}(?:\.{_NUMBER})?(?:alpha|beta|rc)[0-9]+"
_KNOWN_GO = re.compile(_PRERELEASE)
_KNOWN_TOOLCHAIN = re.compile(rf"(?:{_PRERELEASE}|{_NUMBER}\.{_NUMBER}(?:\.{_NUMBER})?)(?:-\S+)?")
_KNOWN_PIN = re.compile(rf"(?:go|v)?(?:{_PRERELEASE}|{_REQUEST.pattern})|latest|system")

# One to three components. Python orders (1, 24) before (1, 24, 0), as Go orders 1.24 before 1.24.0.
type Version = tuple[int, ...]


@dataclass(frozen=True, slots=True)
class Constraint:
    """Releases from `minimum` up, limited to the `pin` version or line when there is one."""

    minimum: Version = ()
    pin: Version = ()


def _go_file(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
    return (("go", Evidence(entry.relative_path)),)


def _directive(entry: InventoryEntry, reader: EntryReader, name: str) -> Evidence | None:
    """Extract the arguments of a top-level line. Go allows one line with one argument, so others stay invalid."""
    content = reader.read_text(entry)
    if content is None:
        return None
    values = []
    in_block = False
    for raw in content.removeprefix("\ufeff").split("\n"):
        line = raw.partition("//")[0].strip()
        if in_block:
            in_block = not line.startswith(")")
        elif line.endswith("("):
            in_block = True
        elif (words := line.split()) and words[0] == name:
            values.append(" ".join(words[1:]))
    value = "\n".join(values)
    return Evidence(entry.relative_path, (name,), value) if value.strip() else None


def _go_line(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    return _directive(entry, reader, "go")


def _toolchain_line(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    declared = _directive(entry, reader, "toolchain")
    # "default" leaves the choice to the go line, so it declares nothing to resolve.
    return None if declared is None or declared.value == "default" else declared


def _version_file(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    content = reader.read_text(entry)
    if content is None:
        return None
    lines = (line.partition("#")[0].split() for line in content.removeprefix("\ufeff").splitlines())
    words = next(filter(None, lines), None)
    return Evidence(entry.relative_path, value=words[0]) if words else None


def _version(value: str) -> Version:
    return tuple(map(int, value.split(".")))


def parse_go_line(value: str) -> Constraint | ParseFailure:
    if _MINIMUM.fullmatch(value):
        return Constraint(minimum=_version(value))
    return ParseFailure.UNSUPPORTED if _KNOWN_GO.fullmatch(value) else ParseFailure.INVALID


def parse_toolchain(value: str) -> Constraint | ParseFailure:
    version = value.removeprefix("go")
    if version == value:
        return ParseFailure.INVALID
    if _MINIMUM.fullmatch(version):
        return Constraint(minimum=_version(version))
    return ParseFailure.UNSUPPORTED if _KNOWN_TOOLCHAIN.fullmatch(version) else ParseFailure.INVALID


def parse_version_file(value: str) -> Constraint | ParseFailure:
    version = value.removeprefix("v")
    if _REQUEST.fullmatch(version):
        return Constraint(pin=_version(version))
    return ParseFailure.UNSUPPORTED if _KNOWN_PIN.fullmatch(value) else ParseFailure.INVALID


def validate_request(value: str) -> bool:
    return value == LATEST or _REQUEST.fullmatch(value) is not None


def _intersect(constraints: tuple[Constraint, ...]) -> Constraint | None:
    minimum = max(item.minimum for item in constraints)
    pin = max((item.pin for item in constraints), key=len)
    if any(item.pin != pin[: len(item.pin)] for item in constraints):
        return None
    # A pinned line is assumed to reach a minimum inside it.
    if pin and minimum[: len(pin)] > pin:
        return None
    return Constraint(minimum, pin)


def _select(shared: Constraint, _: tuple[Constraint, ...]) -> str:
    return ".".join(map(str, shared.pin or shared.minimum))


GO_TOOL = ToolDefinition(
    "go",
    "Go",
    presence=(Rule("go-module", (GO_MOD, GO_WORK), _go_file),),
    installation=InstallationPolicy(
        validate_request,
        (
            (
                VersionSource("module-go", GO_MOD, _go_line, parse_go_line),
                VersionSource("module-toolchain", GO_MOD, _toolchain_line, parse_toolchain),
                VersionSource("workspace-go", GO_WORK, _go_line, parse_go_line),
                VersionSource("workspace-toolchain", GO_WORK, _toolchain_line, parse_toolchain),
            ),
            (VersionSource("version-file", Selector(filename=".go-version"), _version_file, parse_version_file),),
        ),
        VersionOperations(_intersect, _select),
    ),
)
