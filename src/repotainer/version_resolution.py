"""Resolve tool requests using the version declarations in a completed scan."""

from dataclasses import dataclass

from repotainer.detection.engine import evidence_key
from repotainer.detection.model import LATEST, Evidence, InstallationPolicy, ParseFailure, ToolEvidence


@dataclass(frozen=True, slots=True)
class VersionDiagnostic:
    message: str
    evidence: tuple[Evidence, ...]
    ignored: tuple[Evidence, ...] = ()


@dataclass(frozen=True, slots=True)
class VersionChoice:
    request: str
    evidence: tuple[Evidence, ...]


@dataclass(frozen=True, slots=True)
class VersionResolution:
    tool: str
    request: str | None
    diagnostics: tuple[VersionDiagnostic, ...] = ()
    conflict: tuple[Evidence, ...] = ()
    choices: tuple[VersionChoice, ...] = ()


@dataclass(frozen=True, slots=True)
class _Declaration[Constraint]:
    evidence: Evidence
    tier: int
    constraint: Constraint | ParseFailure


def resolve_tool[Constraint](tool: ToolEvidence, policy: InstallationPolicy[Constraint]) -> VersionResolution:
    """Resolve the tool's own version evidence using its registered policy."""
    sources = {source.id: (rank, source) for rank, tier in enumerate(policy.tiers) for source in tier}
    diagnostics = []
    declarations: list[_Declaration[Constraint]] = []
    for item in sorted(tool.evidence, key=evidence_key):
        if item.source is None or item.source[0] != tool.tool:
            continue
        registered = sources.get(item.source[1])
        if registered is None:
            diagnostics.append(VersionDiagnostic("unregistered version source", (item,)))
        elif item.value is not None:
            rank, source = registered
            declarations.append(_Declaration(item, rank, source.parse(item.value)))

    if not declarations:
        return VersionResolution(tool.tool, LATEST, tuple(diagnostics))

    usable = []
    for item in declarations:
        if isinstance(item.constraint, ParseFailure):
            diagnostics.append(
                VersionDiagnostic(
                    f"{item.constraint} version declaration; request compatibility could not be verified",
                    (item.evidence,),
                )
            )
        else:
            usable.append((item, item.constraint))
    if not usable:
        diagnostics.append(
            VersionDiagnostic(
                'using "latest" because no usable version declarations remain',
                tuple(item.evidence for item in declarations),
            )
        )
        return VersionResolution(tool.tool, LATEST, tuple(diagnostics))

    versions = policy.versions
    assert versions is not None
    retained = usable
    parsed = tuple(constraint for _, constraint in retained)
    shared = versions.intersect(parsed)
    if shared is None:
        highest = min(item.tier for item, _ in retained)
        ignored = tuple(item.evidence for item, _ in retained if item.tier > highest)
        if ignored:
            retained = [(item, constraint) for item, constraint in retained if item.tier == highest]
            diagnostics.append(
                VersionDiagnostic(
                    "conflicting declarations; using the highest-priority evidence",
                    tuple(item.evidence for item, _ in retained),
                    ignored,
                )
            )
            parsed = tuple(constraint for _, constraint in retained)
            shared = versions.intersect(parsed)

    provenance = tuple(item.evidence for item, _ in retained)
    if shared is None:
        choices: dict[str, list[Evidence]] = {}
        for item, constraint in retained:
            single = versions.intersect((constraint,))
            if (
                single is not None
                and (request := versions.request(single, (constraint,))) is not None
                and policy.validate_request(request)
            ):
                choices.setdefault(request, []).append(item.evidence)
        if not choices:
            diagnostics.append(VersionDiagnostic('using "latest" (conflict has no usable candidate)', provenance))
            return VersionResolution(tool.tool, LATEST, tuple(diagnostics), provenance)
        ordered = sorted(
            choices, key=lambda request: (choices[request][0].path, choices[request][0].field or (), request)
        )
        return VersionResolution(
            tool.tool,
            None,
            tuple(diagnostics),
            provenance,
            tuple(VersionChoice(request, tuple(choices[request])) for request in ordered),
        )

    request = versions.request(shared, parsed)
    if request is None or not policy.validate_request(request):
        diagnostics.append(
            VersionDiagnostic('using "latest" because the constraints yield no usable request', provenance)
        )
        request = LATEST
    return VersionResolution(tool.tool, request, tuple(diagnostics))
