"""Node.js version syntax and offline request selection."""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from repotainer.detection.model import LATEST, ParseFailure, VersionOperations

type Version = tuple[int, int, int]
# Half-open ranges of stable releases. Prereleases are outside the supported subset.
type Interval = tuple[Version, Version]

LTS = "lts"
# The release Mise resolved `lts` to on 2026-12-30. `lts` only moves forward, so it
# stays a lower bound for `lts` and `latest` when it ages. Update it with _LTS_LINES and
# _NEWEST_RELEASES.
LTS_FLOOR = (26, 15, 1)
_LTS_LINES = {
    "argon": 4,
    "boron": 6,
    "carbon": 8,
    "dubnium": 10,
    "erbium": 12,
    "fermium": 14,
    "gallium": 16,
    "hydrogen": 18,
    "iron": 20,
    "jod": 22,
    "krypton": 24,
    "lithium": 26,
}
_NEXT_LINE = LTS_FLOOR[0] + 1
# Released lines in order of preference: LTS lines, other lines, then 0.x. Node.js never released 1.x to 3.x.
_RELEASED_LINES = (*range(_NEXT_LINE - 1, 3, -2), *range(_NEXT_LINE - 2, 4, -2), 0)
# The newest release in each line on 2026-12-30, as (minor, patch).
_NEWEST_RELEASES = {
    0: (12, 18),
    4: (9, 1),
    5: (12, 0),
    6: (17, 1),
    7: (10, 1),
    8: (17, 0),
    9: (11, 2),
    10: (24, 1),
    11: (15, 0),
    12: (22, 12),
    13: (14, 0),
    14: (21, 3),
    15: (14, 0),
    16: (20, 2),
    17: (9, 1),
    18: (20, 8),
    19: (9, 0),
    20: (20, 2),
    21: (7, 3),
    22: (24, 0),
    23: (11, 1),
    24: (24, 0),
    25: (9, 0),
    26: (15, 1),
}

# node-semver rejects components above JavaScript's largest safe integer.
_MAX_COMPONENT = 2**53 - 1
_FIRST: Version = (0, 0, 0)
_END: Version = (_MAX_COMPONENT + 1, 0, 0)

_NUMBER = r"(?:0|[1-9][0-9]*)"
_IDENTIFIERS = r"[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*"
_PRERELEASE_ID = r"(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
_SUFFIX = rf"(?P<pre>-{_PRERELEASE_ID}(?:\.{_PRERELEASE_ID})*)?(?:\+{_IDENTIFIERS})?"
_REQUEST = re.compile(rf"{_NUMBER}(?:\.{_NUMBER}){{0,2}}")
_PIN = re.compile(rf"v?({_NUMBER})(?:\.({_NUMBER})(?:\.({_NUMBER}))?)?")
_KNOWN_PIN = re.compile(
    rf"(?:node-)?v?{_NUMBER}(?:\.{_NUMBER}(?:\.{_NUMBER}{_SUFFIX})?)?"
    r"|iojs(?:-v?[0-9]+(?:\.[0-9]+){0,2})?|lts/(?:\*|-[1-9][0-9]*|[a-z]+)|node|latest|stable|unstable|system"
)
_X = rf"(?:{_NUMBER}|[xX*])"
_COMPARATOR = re.compile(
    rf"(?P<operator>~>?|\^|[<>]=?|)(?P<prefix>[v= ]*)(?P<major>{_X})(?:\.(?P<minor>{_X})(?:\.(?P<patch>{_X}){_SUFFIX})?)?"
)
_SPLIT_OPERATOR = re.compile(r"([<>]) =(?! )")
_OPERATOR_SPACE = re.compile(r"(?<![<>=])([<>]=?|=) (?=[v0-9xX*]|=(?! ))|(~>(?! =)|[~^]) ")


@dataclass(frozen=True, slots=True)
class Constraint:
    """A union of ordered, disjoint intervals, or a moving alias at or above the LTS floor."""

    intervals: tuple[Interval, ...]
    alias: str | None = None


def validate_request(value: str) -> bool:
    return value in {LATEST, LTS} or _REQUEST.fullmatch(value) is not None


def _span(parts: tuple[int, ...]) -> Interval:
    """The releases covered by a version with zero to three components."""
    match parts:
        case ():
            return _FIRST, _END
        case (major,):
            return (major, 0, 0), (major + 1, 0, 0)
        case (major, minor):
            return (major, minor, 0), (major, minor + 1, 0)
        case (major, minor, patch):
            return (major, minor, patch), (major, minor, patch + 1)
    raise ValueError(parts)


def _numbers(components: Iterable[str | None]) -> tuple[int, ...] | None:
    """Convert leading numeric components, or return None when one is too large."""
    result = []
    for component in components:
        if component is None or component in "xX*":
            break
        # Check the length first so Python never converts an unbounded digit string.
        if len(component) > 16 or (number := int(component)) > _MAX_COMPONENT:
            return None
        result.append(number)
    return tuple(result)


def parse_node_version(value: str) -> Constraint | ParseFailure:
    """Parse a numeric `.node-version` value."""
    match = _PIN.fullmatch(value)
    if match is None:
        return ParseFailure.UNSUPPORTED if _KNOWN_PIN.fullmatch(value) else ParseFailure.INVALID
    parts = _numbers(match.groups())
    return ParseFailure.INVALID if parts is None else Constraint((_span(parts),))


def parse_nvmrc(value: str) -> Constraint | ParseFailure:
    """Parse the version or alias from an `.nvmrc` file."""
    alias = {"node": LATEST, "lts/*": LTS}.get(value)
    if alias is not None:
        return Constraint(((LTS_FLOOR, _END),), alias)
    line = _LTS_LINES.get(value.removeprefix("lts/")) if value.startswith("lts/") else None
    return parse_node_version(value) if line is None else Constraint((_span((line,)),))


def _comparator(operator: str, parts: tuple[int, ...]) -> Interval:
    start, end = _span(parts)
    match operator:
        case ">=":
            return start, _END
        case ">":
            return end, _END
        case "<=":
            return _FIRST, end
        case "<":
            return _FIRST, start
        case "~" | "~>":
            return start, _span(parts[:2])[1]
        case "^":
            # Keep the leftmost nonzero component, or the last one given.
            fixed = next((index for index, part in enumerate(parts) if part), len(parts) - 1) + 1
            return start, _span(parts[:fixed])[1]
    return start, end


def _parse_alternative(text: str) -> tuple[Interval, bool] | None:
    """Intersect one `||` alternative and report whether it uses a prerelease."""
    text = " ".join(text.split())
    tokens = text.split(" - ")
    hyphen = len(tokens) == 2
    if not hyphen:
        tokens = _OPERATOR_SPACE.sub(r"\1\2", _SPLIT_OPERATOR.sub(r"\1=", text)).split()
    start, end = _FIRST, _END
    prerelease = False
    for position, token in enumerate(tokens):
        match = _COMPARATOR.fullmatch(token)
        if match is None or (hyphen and match["operator"]):
            return None
        components = (match["major"], match["minor"], match["patch"])
        parts = _numbers(components)
        if parts is None:
            return None
        prerelease |= match["pre"] is not None
        operator = (">=", "<=")[position] if hyphen else match["operator"]
        if operator not in {"^", "~", "~>"}:
            # Unlike caret and tilde, these forms allow only `v` before a full version, or `=` when it is
            # the operator. Outside a hyphen range, a number cannot follow a wildcard.
            prefixes = {"", "v"} if operator else {"", "v", "=", "=v"}
            if len(parts) == 3 and match["prefix"] not in prefixes:
                return None
            if not hyphen and any(item not in {None, "x", "X", "*"} for item in components[len(parts) :]):
                return None
        lower, upper = _comparator(operator, parts)
        start, end = max(start, lower), min(end, upper)
    return (start, end), prerelease


def parse_range(value: str) -> Constraint | ParseFailure:
    """Parse an npm version range, following node-semver without prereleases."""
    intervals: list[Interval] = []
    unsupported = False
    for text in value.split("||"):
        parsed = _parse_alternative(text)
        if parsed is None:
            return ParseFailure.INVALID
        interval, prerelease = parsed
        unsupported |= prerelease
        if interval[0] < interval[1]:
            intervals.append(interval)
    if unsupported:
        return ParseFailure.UNSUPPORTED
    merged: list[Interval] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = merged[-1][0], max(end, merged[-1][1])
        else:
            merged.append((start, end))
    return Constraint(tuple(merged))


def _overlap(constraints: tuple[Constraint, ...]) -> tuple[Interval, ...]:
    # Each constraint's intervals are disjoint, so a region is shared when every constraint is active.
    # Closing events sort before opening events at the same version.
    events = sorted(event for item in constraints for start, end in item.intervals for event in ((start, 1), (end, -1)))
    result = []
    active = 0
    opened = _FIRST
    for version, change in events:
        if active == len(constraints):
            result.append((opened, version))
        active += change
        if active == len(constraints):
            opened = version
    return tuple(result)


def _intersect(constraints: tuple[Constraint, ...]) -> Constraint | None:
    intervals = _overlap(constraints)
    if not intervals:
        return None
    aliases = {item.alias for item in constraints if item.alias is not None}
    if not aliases:
        return Constraint(intervals)
    # An alias can name any release from the floor up, so agreement requires every such release.
    if len(aliases) == 1 and intervals == ((LTS_FLOOR, _END),):
        return Constraint(intervals, aliases.pop())
    return None


def _line_request(line: int, intervals: tuple[Interval, ...]) -> str | None:
    """Request the newest allowed releases in a line, stopping below an upper bound that known releases reach."""
    first, following = _span((line,))
    allowed = [(start, min(end, following)) for start, end in intervals if start < following and end > first]
    if not allowed:
        return None
    start, end = allowed[-1]
    if end == following:
        return str(line)
    _, minor, patch = end
    newest = _NEWEST_RELEASES.get(line)
    if newest is not None and start <= (line, *newest):
        # A bound past the newest known release can name one that does not exist, so request the line instead.
        beyond = (minor, patch - 1) > newest if patch else minor - 1 > newest[0]
        if beyond:
            return str(line)
    return f"{line}.{minor}.{patch - 1}" if patch else f"{line}.{minor - 1}"


def _select(shared: Constraint, _: tuple[Constraint, ...]) -> str | None:
    if shared.alias is not None:
        return shared.alias
    intervals = shared.intervals
    start, end = intervals[0]
    if len(intervals) == 1 and end == _span(start)[1]:
        return ".".join(map(str, start))
    if intervals[-1][0] <= LTS_FLOOR and intervals[-1][1] == _END:
        return LTS
    for line in _RELEASED_LINES:
        if (request := _line_request(line, intervals)) is not None:
            return request
    # Later lines are unknown. The earliest allowed one is the most likely to exist.
    upcoming = next((start for start, end in intervals if end > (_NEXT_LINE, 0, 0)), None)
    return None if upcoming is None else _line_request(max(upcoming[0], _NEXT_LINE), intervals)


NODE_VERSIONS = VersionOperations(_intersect, _select)
