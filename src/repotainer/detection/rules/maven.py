import re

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
from repotainer.detection.rules.pom import POM
from repotainer.detection.rules.sdkmanrc import SDKMANRC, candidate
from repotainer.scanning.inventory import InventoryEntry

_NUMBER = r"(?:0|[1-9][0-9]{0,8})"
_RELEASE = re.compile(rf"{_NUMBER}\.{_NUMBER}\.{_NUMBER}(?:-(?:alpha|beta|rc)-{_NUMBER})?")
_DISTRIBUTION_URL = re.compile(r"^[ \t]*distributionUrl[ \t]*[=:][ \t]*(\S+)", re.MULTILINE)
_DISTRIBUTION = re.compile(rf"apache-maven-({_RELEASE.pattern})-bin\.(?:zip|tar\.gz)")


def _maven_file(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
    return (("maven", Evidence(entry.relative_path)),)


def _wrapper(entry: InventoryEntry, reader: EntryReader) -> Evidence:
    text = reader.read_text(entry)
    urls = _DISTRIBUTION_URL.findall(text.removeprefix("\ufeff")) if text is not None else []
    # Keep only the file name, because the URL can contain a password and evidence is printed.
    name = urls[-1].replace("\\", "").partition("?")[0].rpartition("/")[2] if urls else ""
    return Evidence(entry.relative_path, ("distributionUrl",), name) if name else Evidence(entry.relative_path)


def _sdkmanrc(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    return candidate(entry, reader, "maven")


def parse_distribution(value: str) -> str | ParseFailure:
    """Parse the version in the file name of a Maven download."""
    match = _DISTRIBUTION.fullmatch(value)
    return ParseFailure.UNSUPPORTED if match is None else match[1]


def parse_release(value: str) -> str | ParseFailure:
    return value if _RELEASE.fullmatch(value) else ParseFailure.INVALID


def validate_request(value: str) -> bool:
    return value == LATEST or _RELEASE.fullmatch(value) is not None


def _intersect(constraints: tuple[str, ...]) -> str | None:
    return constraints[0] if len(set(constraints)) == 1 else None


def _select(shared: str, _: tuple[str, ...]) -> str:
    return shared


MAVEN_TOOL = ToolDefinition(
    "maven",
    "Maven",
    presence=(Rule("maven-project", (POM,), _maven_file),),
    installation=InstallationPolicy(
        validate_request,
        (
            (VersionSource("wrapper", Selector(filename="maven-wrapper.properties"), _wrapper, parse_distribution),),
            (VersionSource("sdkmanrc", SDKMANRC, _sdkmanrc, parse_release),),
        ),
        VersionOperations(_intersect, _select),
    ),
)
