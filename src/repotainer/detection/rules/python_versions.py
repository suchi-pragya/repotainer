"""Python version syntax and offline request selection."""

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, replace

from repotainer.detection.model import LATEST, ParseFailure, VersionOperations

type Version = tuple[int, int, int, int, int]

_PHASE = {"a": 0, "b": 1, "rc": 2}
_FINAL = 3
_FIRST = (0, 0, 0, 0, 0)
_COMPONENT = r"(?:0|[1-9][0-9]*)"
_PRE = rf"(a|b|rc)({_COMPONENT})"
_PIN = re.compile(rf"({_COMPONENT})\.({_COMPONENT})(?:\.({_COMPONENT})(?:{_PRE})?)?")
_OPERAND = re.compile(rf"([0-9]+(?:\.[0-9]+){{0,2}})(?:{_PRE})?", re.IGNORECASE)
_CLAUSE = re.compile(r"(===|~=|==|!=|<=|>=|<|>)\s*(\S+)")
# A name, a string, or a bracket starts an expression. Every version specifier starts with an operator.
_CODE = re.compile(r"[A-Za-z_'\"(\[{]")
# Poetry separates alternatives with "|" or "||" and clauses with commas or spaces.
_POETRY_OR = re.compile(r"\s*\|\|?\s*")
_POETRY_AND = re.compile(r"(?<!^)(?<![\^~=>< ,]) *(?<!-)[, ](?!-) *(?!,|$)")
_POETRY_CLAUSE = re.compile(r"(\^|~=|~|==|=|!=|<>|<=|>=|<|>)?\s*v?([^\s*]+?)((?:\.\*)+)?", re.IGNORECASE)
_POETRY_ANY = re.compile(r"v?[x*](?:\.[x*])*", re.IGNORECASE)
# Recognize common PEP 440 forms outside the resolver's implemented subset.
_KNOWN_VERSION = re.compile(
    r"v?(?:[0-9]+!)?[0-9]+(?:\.[0-9]+)*"
    r"(?:[-_.]?(?:a|b|rc|alpha|beta|c|pre|preview)[-_.]?[0-9]*)?"
    r"(?:-[0-9]+|[-_.]?(?:post|rev|r)[-_.]?[0-9]*)?"
    r"(?:[-_.]?dev[-_.]?[0-9]*)?(?:\+[a-z0-9]+(?:[-_.][a-z0-9]+)*)?",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class _Interval:
    """A half-open interval of Python versions."""

    start: Version = _FIRST
    end: Version | None = None


@dataclass(frozen=True, slots=True)
class _Constraint:
    intervals: tuple[_Interval, ...]
    anchored: bool
    admits_prereleases: bool = False


def is_python_request(value: str) -> bool:
    return _PIN.fullmatch(value) is not None


def validate_request(value: str) -> bool:
    return value == LATEST or is_python_request(value)


def _version(parts: tuple[int, ...], phase: int = _FINAL, number: int = 0) -> Version:
    return parts[0], parts[1] if len(parts) > 1 else 0, parts[2] if len(parts) > 2 else 0, phase, number


def _first_prerelease(version: Version) -> Version:
    return version[0], version[1], version[2], 0, 0


def _successor(version: Version) -> Version:
    major, minor, patch, phase, number = version
    if phase == _FINAL:
        return major, minor, patch + 1, 0, 0
    return major, minor, patch, phase, number + 1


def _first_final(version: Version) -> Version:
    return version[0], version[1], version[2], _FINAL, 0


def _prefix(parts: tuple[int, ...]) -> _Interval:
    upper = (parts[0] + 1, 0) if len(parts) == 1 else (parts[0], parts[1] + 1)
    return _Interval(_version(parts, 0), _version(upper, 0))


def _interval(start: Version = _FIRST, end: Version | None = None) -> tuple[_Interval, ...]:
    return (_Interval(start, end),) if end is None or start < end else ()


def _sweep(events: Iterable[tuple[Version, int]], required: int) -> tuple[_Interval, ...]:
    """Consume sorted, coalesced events once, keeping regions covered by every input."""
    result = []
    active = 0
    start = None
    for boundary, delta in events:
        previous = active
        active += delta
        if previous < required <= active:
            start = boundary
        elif active < required <= previous:
            assert start is not None
            result.append(_Interval(start, boundary))
            start = None
    if start is not None:
        result.append(_Interval(start))
    return tuple(result)


def _overlap(inputs: tuple[tuple[_Interval, ...], ...]) -> tuple[_Interval, ...]:
    if not inputs:
        return (_Interval(),)
    if len(inputs) == 1:
        return inputs[0]
    if not all(inputs):
        return ()
    events: defaultdict[Version, int] = defaultdict(int)
    for intervals in inputs:
        for interval in intervals:
            events[interval.start] += 1
            if interval.end is not None:
                events[interval.end] -= 1
    return _sweep(sorted(events.items()), len(inputs))


def _union(inputs: Iterable[tuple[_Interval, ...]]) -> tuple[_Interval, ...]:
    events: defaultdict[Version, int] = defaultdict(int)
    for intervals in inputs:
        for interval in intervals:
            events[interval.start] += 1
            if interval.end is not None:
                events[interval.end] -= 1
    return _sweep(sorted(events.items()), 1)


def _combine(constraints: tuple[_Constraint, ...]) -> _Constraint:
    return _Constraint(
        _overlap(tuple(item.intervals for item in constraints)),
        any(item.anchored for item in constraints),
        any(item.admits_prereleases for item in constraints),
    )


def _specifier(operator: str, parts: tuple[int, ...], version: Version, wildcard: bool) -> _Constraint:
    prerelease = version[3] != _FINAL
    exact = _prefix(parts) if wildcard else _Interval(version, _successor(version))
    anchored = operator in {"==", "~=", ">=", ">"}
    admits = prerelease and operator != "!="
    match operator:
        case "!=":
            assert exact.end is not None
            intervals = (*_interval(end=exact.start), _Interval(exact.end))
        case "==":
            intervals = (exact,)
        case "~=":
            intervals = (_Interval(version, _prefix(parts[:-1]).end),)
        case ">=":
            intervals = (_Interval(version),)
        case ">":
            intervals = (_Interval(_successor(version)),)
        case "<=":
            intervals = (_Interval(end=_successor(version)),)
        case "<":
            intervals = _interval(end=version if prerelease else _first_prerelease(version))
        case _:
            raise ValueError(operator)
    return _Constraint(intervals, anchored, admits)


def parse_pin(value: str) -> _Constraint | ParseFailure:
    match = _PIN.fullmatch(value)
    if match is None:
        return ParseFailure.UNSUPPORTED if _KNOWN_VERSION.fullmatch(value) else ParseFailure.INVALID
    major, minor, patch, phase, number = match.groups()
    try:
        parts = (int(major), int(minor))
        if patch is None:
            return _Constraint((_prefix(parts),), True)
        parts = (*parts, int(patch))
        version = _version(parts, _PHASE[phase] if phase else _FINAL, int(number or "0"))
    except ValueError:
        return ParseFailure.UNSUPPORTED
    return _specifier("==", parts, version, False)


def _parse_clause(clause: str) -> _Constraint | ParseFailure:
    parsed = _CLAUSE.fullmatch(clause.strip())
    if parsed is None:
        return ParseFailure.INVALID
    operator, operand = parsed.groups()
    if operator == "===":
        return ParseFailure.UNSUPPORTED
    wildcard = operand.endswith(".*")
    release = operand.removesuffix(".*")
    if wildcard and (operator not in {"==", "!="} or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", release)):
        return ParseFailure.INVALID
    if "+" in release and operator not in {"==", "!="}:
        return ParseFailure.INVALID
    match = _OPERAND.fullmatch(release)
    if match is None:
        return ParseFailure.UNSUPPORTED if _KNOWN_VERSION.fullmatch(release) else ParseFailure.INVALID
    numeric, phase, number = match.groups()
    components = numeric.split(".")
    if operator == "~=" and len(components) < 2:
        return ParseFailure.INVALID
    if (wildcard and len(components) > 2) or (phase and (len(components) != 3 or not release.islower())):
        return ParseFailure.UNSUPPORTED
    try:
        parts = tuple(map(int, components))
        version = _version(parts, _PHASE[phase] if phase else _FINAL, int(number or "0"))
    except ValueError:
        return ParseFailure.UNSUPPORTED
    return _specifier(operator, parts, version, wildcard)


def parse_manifest(value: str) -> _Constraint | ParseFailure:
    constraints = []
    failure = None
    for clause in value.split(","):
        parsed = _parse_clause(clause)
        if parsed == ParseFailure.INVALID:
            return ParseFailure.INVALID
        if parsed == ParseFailure.UNSUPPORTED:
            failure = parsed
        else:
            assert isinstance(parsed, _Constraint)
            constraints.append(parsed)
    return failure if failure is not None else _combine(tuple(constraints))


def parse_setup(value: str) -> _Constraint | ParseFailure:
    """Parse `python_requires` from a `setup.py`, where the value can also be code."""
    parsed = parse_manifest(value)
    return ParseFailure.UNSUPPORTED if parsed == ParseFailure.INVALID and _CODE.match(value) else parsed


def _poetry_upper(operator: str, parts: tuple[int, ...]) -> tuple[int, ...]:
    """Return the first release past a caret or tilde range."""
    if operator == "~":
        return (parts[0] + 1,) if len(parts) == 1 else (parts[0], parts[1] + 1)
    # A caret range ends where the leftmost nonzero component changes.
    position = next((index for index, part in enumerate(parts) if part), len(parts) - 1)
    return (*parts[:position], parts[position] + 1)


def _parse_poetry_clause(clause: str) -> _Constraint | ParseFailure:
    if _POETRY_ANY.fullmatch(clause):
        return _Constraint((_Interval(),), False)
    parsed = _POETRY_CLAUSE.fullmatch(clause)
    if parsed is None:
        return ParseFailure.INVALID
    operator, release, wildcard = parsed.groups()
    if operator == "<>":
        # Poetry reads this as equality, which is unlikely to be what the author meant.
        return ParseFailure.UNSUPPORTED
    if operator in {None, "="}:
        operator = "=="
    if operator not in {"^", "~"}:
        # Poetry ignores a wildcard after an ordering operator.
        suffix = ".*" if wildcard and operator in {"==", "!="} else ""
        return _parse_clause(f"{operator}{release}{suffix}")
    lower = ParseFailure.INVALID if wildcard else _parse_clause(f">={release}")
    if isinstance(lower, ParseFailure):
        return lower
    start = lower.intervals[0].start
    try:
        end = _version(_poetry_upper(operator, start[: release.count(".") + 1]), 0)
    except ValueError:
        return ParseFailure.UNSUPPORTED
    return replace(lower, intervals=(_Interval(start, end),))


def parse_poetry(value: str) -> _Constraint | ParseFailure:
    """Parse the Python constraint of a Poetry project."""
    alternatives = []
    failure = None
    for alternative in _POETRY_OR.split(value.strip()):
        clauses = []
        for clause in _POETRY_AND.split(alternative.rstrip(",").rstrip()):
            parsed = _parse_poetry_clause(clause)
            if parsed == ParseFailure.INVALID:
                return ParseFailure.INVALID
            if parsed == ParseFailure.UNSUPPORTED:
                failure = parsed
            else:
                assert isinstance(parsed, _Constraint)
                clauses.append(parsed)
        alternatives.append(_combine(tuple(clauses)))
    if failure is not None:
        return failure
    return _Constraint(
        _union(item.intervals for item in alternatives),
        # An alternative without a lower bound leaves the whole union without one.
        all(item.anchored for item in alternatives),
        any(item.admits_prereleases for item in alternatives),
    )


def _stable(intervals: tuple[_Interval, ...]) -> tuple[_Interval, ...]:
    """Project each interval onto finals and join adjacent projected regions."""
    result: list[_Interval] = []
    for interval in intervals:
        start = _first_final(interval.start)
        end = _first_final(interval.end) if interval.end is not None else None
        if end is not None and start >= end:
            continue
        if result and result[-1].end == start:
            start = result.pop().start
        result.append(_Interval(start, end))
    return tuple(result)


def _intersection(constraints: tuple[_Constraint, ...]) -> _Constraint | None:
    result = _combine(constraints)
    # Keep the original boundaries on each declaration so a tier retry can
    # recompute prerelease admission from only its retained evidence.
    if not result.admits_prereleases:
        result = replace(result, intervals=_stable(result.intervals))
    return result if result.intervals else None


def _stable_request(constraint: _Constraint) -> str | None:
    if constraint.anchored:
        major, minor, *_ = constraint.intervals[0].start
    else:
        cap = constraint.intervals[-1].end
        if cap is None:
            return None
        major, minor, patch, *_ = cap
        if patch == 0:
            if minor == 0:
                return None
            minor -= 1

    series = _prefix((major, minor))
    assert series.end is not None
    stable_series = _Interval(_first_final(series.start), _first_final(series.end))
    patches = _overlap((constraint.intervals, (stable_series,)))
    assert patches
    end = patches[-1].end
    if end == stable_series.end:
        return f"{major}.{minor}" if len(patches) == 1 else None
    assert end is not None
    return f"{major}.{minor}.{end[2] - 1}"


def _exact_pin(constraint: _Constraint) -> Version | None:
    if len(constraint.intervals) == 1:
        interval = constraint.intervals[0]
        if interval.end == _successor(interval.start):
            return interval.start
    return None


def _contains(constraint: _Constraint, version: Version) -> bool:
    return any(item.start <= version and (item.end is None or version < item.end) for item in constraint.intervals)


def _format(version: Version) -> str:
    major, minor, patch, phase, number = version
    release = f"{major}.{minor}.{patch}"
    return release if phase == _FINAL else f"{release}{('a', 'b', 'rc')[phase]}{number}"


def _select(constraint: _Constraint, declarations: tuple[_Constraint, ...]) -> str | None:
    try:
        if not constraint.admits_prereleases:
            return _stable_request(constraint)
        candidate = next(
            (pin for declaration in declarations if (pin := _exact_pin(declaration)) and _contains(constraint, pin)),
            None,
        )
        if candidate is None:
            finals = _stable(constraint.intervals)
            candidate = finals[0].start if finals else constraint.intervals[0].start
        if candidate is not None and all(_contains(item, candidate) for item in declarations):
            return _format(candidate)
    except ValueError:
        # Arithmetic on an input at Python's integer string limit can produce
        # a component too large to serialize as a request.
        return None
    return None


PYTHON_VERSIONS = VersionOperations(_intersection, _select)
