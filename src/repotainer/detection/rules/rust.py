import re
from collections.abc import Mapping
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

CARGO_MANIFEST = Selector(filename="Cargo.toml")
TOOLCHAIN_FILE = Selector(filename="rust-toolchain.toml")

_NUMBER = r"(?:0|[1-9][0-9]{0,8})"
_VERSION = re.compile(rf"{_NUMBER}(?:\.{_NUMBER}){{0,2}}")
_RELEASE = re.compile(rf"{_NUMBER}\.{_NUMBER}(?:\.{_NUMBER})?")
_DATE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
_CHANNEL = re.compile(rf"stable|beta|nightly(?:-{_DATE})?")
# Other names that rustup can install: archived stable and beta, prereleases, and a host suffix.
_KNOWN_CHANNEL = re.compile(
    rf"(?:stable|beta|nightly|{_RELEASE.pattern}(?:-beta(?:\.[0-9]+)?)?)(?:-{_DATE})?(?:-[a-z][a-z0-9_]*)*"
)

type Version = tuple[int, ...]


@dataclass(frozen=True, slots=True)
class Constraint:
    """Releases from `minimum` up, limited to a `pin` version or line, or to a named `channel`."""

    minimum: Version = ()
    pin: Version = ()
    channel: str = ""


def _rust_file(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
    return (("rust", Evidence(entry.relative_path)),)


def _field(entry: InventoryEntry, reader: EntryReader, *keys: str) -> Evidence | None:
    value: object = reader.read_toml(entry)
    for key in keys:
        value = value.get(key) if isinstance(value, Mapping) else None
    return Evidence(entry.relative_path, keys, value) if isinstance(value, str) and value.strip() else None


def _channel(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    return _field(entry, reader, "toolchain", "channel")


def _package(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    # A member that inherits the workspace version has a table here, and the workspace declares the value.
    return _field(entry, reader, "package", "rust-version")


def _workspace(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    return _field(entry, reader, "workspace", "package", "rust-version")


def _version(value: str) -> Version:
    return tuple(map(int, value.split(".")))


def parse_channel(value: str) -> Constraint | ParseFailure:
    if _RELEASE.fullmatch(value):
        return Constraint(pin=_version(value))
    if _CHANNEL.fullmatch(value):
        return Constraint(channel=value)
    return ParseFailure.UNSUPPORTED if _KNOWN_CHANNEL.fullmatch(value) else ParseFailure.INVALID


def parse_rust_version(value: str) -> Constraint | ParseFailure:
    return Constraint(minimum=_version(value)) if _VERSION.fullmatch(value) else ParseFailure.INVALID


def validate_request(value: str) -> bool:
    return value == LATEST or any(form.fullmatch(value) for form in (_VERSION, _CHANNEL))


def _intersect(constraints: tuple[Constraint, ...]) -> Constraint | None:
    minimum = max(item.minimum for item in constraints)
    pin = max((item.pin for item in constraints), key=len)
    channels = {item.channel for item in constraints if item.channel}
    if any(item.pin != pin[: len(item.pin)] for item in constraints):
        return None
    if len(channels) > 1 or (channels and pin):
        return None
    # A pinned line is assumed to reach a minimum inside it, and a channel to reach any minimum.
    if pin and minimum[: len(pin)] > pin:
        return None
    return Constraint(minimum, pin, next(iter(channels), ""))


def _select(shared: Constraint, _: tuple[Constraint, ...]) -> str:
    return shared.channel or ".".join(map(str, shared.pin or shared.minimum))


RUST_TOOL = ToolDefinition(
    "rust",
    "Rust",
    presence=(Rule("rust-project", (CARGO_MANIFEST, TOOLCHAIN_FILE), _rust_file),),
    installation=InstallationPolicy(
        validate_request,
        (
            (VersionSource("toolchain-channel", TOOLCHAIN_FILE, _channel, parse_channel),),
            (
                VersionSource("package-rust-version", CARGO_MANIFEST, _package, parse_rust_version),
                VersionSource("workspace-rust-version", CARGO_MANIFEST, _workspace, parse_rust_version),
            ),
        ),
        VersionOperations(_intersect, _select),
    ),
)
