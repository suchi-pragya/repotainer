import re
from functools import partial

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
from repotainer.detection.rules.properties import wrapper_distribution
from repotainer.detection.rules.sdkmanrc import SDKMANRC, candidate
from repotainer.scanning.inventory import InventoryEntry

_NUMBER = r"(?:0|[1-9][0-9]{0,8})"
_RELEASE = re.compile(rf"({_NUMBER}\.{_NUMBER})(\.{_NUMBER})?")
_REQUEST = re.compile(rf"{_NUMBER}\.{_NUMBER}\.{_NUMBER}")
_DISTRIBUTION = re.compile(r"gradle-([0-9.]+)-(?:bin|all)\.zip")
_KNOWN_RELEASE = re.compile(rf"{_RELEASE.pattern}-[0-9A-Za-z.+-]+")
_SCRIPTS = ("build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts")


def _gradle_file(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
    return (("gradle", Evidence(entry.relative_path)),)


def parse_release(value: str) -> str | ParseFailure:
    """Parse a release. Gradle names a first release `8.10`, but Mise reads that as the newest 8.10 patch."""
    if match := _RELEASE.fullmatch(value):
        return match[1] + (match[2] or ".0")
    return ParseFailure.UNSUPPORTED if _KNOWN_RELEASE.fullmatch(value) else ParseFailure.INVALID


def parse_distribution(value: str) -> str | ParseFailure:
    """Parse the version in the file name of a Gradle download."""
    match = _DISTRIBUTION.fullmatch(value)
    release = parse_release(match[1]) if match else ParseFailure.UNSUPPORTED
    return ParseFailure.UNSUPPORTED if isinstance(release, ParseFailure) else release


def validate_request(value: str) -> bool:
    return value == LATEST or _REQUEST.fullmatch(value) is not None


def _intersect(constraints: tuple[str, ...]) -> str | None:
    return constraints[0] if len(set(constraints)) == 1 else None


def _select(shared: str, _: tuple[str, ...]) -> str:
    return shared


GRADLE_TOOL = ToolDefinition(
    "gradle",
    "Gradle",
    presence=(Rule("gradle-project", tuple(Selector(filename=name) for name in _SCRIPTS), _gradle_file),),
    installation=InstallationPolicy(
        validate_request,
        (
            (
                VersionSource(
                    "wrapper", Selector(filename="gradle-wrapper.properties"), wrapper_distribution, parse_distribution
                ),
            ),
            (VersionSource("sdkmanrc", SDKMANRC, partial(candidate, name="gradle"), parse_release),),
        ),
        VersionOperations(_intersect, _select),
    ),
)
