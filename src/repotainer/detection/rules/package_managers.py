"""Version syntax and offline request selection shared by pnpm, Yarn, and Bun."""

import re

from repotainer.detection.model import LATEST, ParseFailure, VersionOperations
from repotainer.detection.rules.node_versions import NODE_VERSIONS, Constraint, parse_range

_EXACT = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?")
_REQUEST = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){0,2}")


def parse_package_manager(value: str) -> Constraint | ParseFailure:
    """Parse the exact version that `packageManager` requires."""
    if value.startswith(("https://", "http://")):
        return ParseFailure.UNSUPPORTED
    return parse_range(value) if _EXACT.fullmatch(value) else ParseFailure.INVALID


def validate_request(value: str) -> bool:
    return value == LATEST or _REQUEST.fullmatch(value) is not None


def _select(shared: Constraint, _: tuple[Constraint, ...]) -> str:
    """Request the newest allowed releases, using only the declared upper bound."""
    unbounded = parse_range("*")
    assert isinstance(unbounded, Constraint)
    end = shared.intervals[-1][1]
    if end == unbounded.intervals[-1][1]:
        return LATEST
    major, minor, patch = end
    if patch:
        return f"{major}.{minor}.{patch - 1}"
    return f"{major}.{minor - 1}" if minor else str(major - 1)


PACKAGE_MANAGER_VERSIONS = VersionOperations(NODE_VERSIONS.intersect, _select)
