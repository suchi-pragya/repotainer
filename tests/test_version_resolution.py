import unittest
from itertools import combinations

from repotainer.detection import BUILTIN_REGISTRY
from repotainer.detection.model import (
    Evidence,
    InstallationPolicy,
    Selector,
    ToolEvidence,
    VersionOperations,
    VersionSource,
)
from repotainer.detection.rules.python_versions import _sweep
from repotainer.version_resolution import VersionChoice, VersionResolution, resolve_tool


def pin(value: str, *directory: str) -> Evidence:
    return Evidence((*directory, ".python-version"), value=value, source=("python", "version-file"))


def requirement(value: str, *directory: str) -> Evidence:
    return Evidence(
        (*directory, "pyproject.toml"), ("project", "requires-python"), value, ("python", "requires-python")
    )


def poetry(value: str, *directory: str) -> Evidence:
    return Evidence(
        (*directory, "pyproject.toml"),
        ("tool", "poetry", "dependencies", "python"),
        value,
        ("python", "poetry-python"),
    )


def resolve_builtin(evidence: ToolEvidence) -> VersionResolution:
    tool = BUILTIN_REGISTRY.get(evidence.tool)
    assert tool is not None and tool.installation is not None
    return resolve_tool(evidence, tool.installation)


class VersionResolutionTests(unittest.TestCase):
    def test_resolves_supported_declarations(self) -> None:
        cases = (
            ((pin("3.11.9"), requirement("<3.12")), "3.11.9"),
            ((pin("3.12.8"), requirement(">=3.12.5,<3.13")), "3.12.8"),
            ((pin("3.12"), requirement(">=3.12.5,<3.13")), "3.12"),
            ((pin("3.12"),), "3.12"),
            ((requirement("==3.12"),), "3.12.0"),
            ((requirement("==3.12.*"),), "3.12"),
            ((requirement(">=3.12,!=3.12.*"),), "3.13"),
            ((requirement(">=3.12,!=3.*"),), "4.0"),
            ((requirement("<3.12"),), "3.11"),
            ((requirement("<3.13,!=3.12.*"),), "3.11"),
            ((requirement("!=3.12.0,<3.13.0"),), "3.12"),
            ((requirement(">=3.13.4"),), "3.13"),
            ((requirement(">=3.13.4,<3.13.8"),), "3.13.7"),
            ((requirement(">=3.13.4,<3.13.8,!=3.13.7"),), "3.13.6"),
            ((requirement(">3.13.4, <=3.13.5"),), "3.13.5"),
            ((requirement("~=3.12.5"),), "3.12"),
            ((requirement(">=3.12.3,<=3.99999.2"),), "3.12"),
            ((requirement(">=3.12.9,>=3.99999.2"),), "3.99999"),
            ((requirement(">=3.13.4,!=3.13.4"),), "3.13"),
            ((requirement("<=3.13.2"),), "3.13.2"),
            ((requirement(">=3.13,!=3.13.0rc1"),), "3.13"),
        )
        for evidence, expected in cases:
            with self.subTest(evidence=evidence):
                result = resolve_builtin(ToolEvidence("python", evidence))
                self.assertEqual(result.request, expected)
                self.assertEqual(result.diagnostics, ())
                self.assertEqual(result.conflict, ())

    def test_resolves_poetry_constraints(self) -> None:
        cases = (
            ((poetry("^3.11"),), "3.11"),
            ((poetry("^3.11.2"),), "3.11"),
            ((poetry("~3.12"),), "3.12"),
            ((poetry("~3.12.4"),), "3.12"),
            ((poetry("~3"), pin("3.13")), "3.13"),
            ((poetry("3.12.4"),), "3.12.4"),
            ((poetry("3.12"),), "3.12.0"),
            ((poetry("=3.12.4"),), "3.12.4"),
            ((poetry("3.12.*"),), "3.12"),
            ((poetry(">=3.11,<3.13"),), "3.11"),
            ((poetry(">= 3.11 < 3.13,"),), "3.11"),
            ((poetry(">=3.11.*"),), "3.11"),
            ((poetry("<3.13"),), "3.12"),
            ((poetry("^3.11,!=3.11.*"),), "3.12"),
            ((poetry("~3.13 || ~3.11"),), "3.11"),
            ((poetry("~3.11 | ~3.12"), pin("3.12.4")), "3.12.4"),
            ((poetry("<3.12 || ~3.13"),), "3.13"),
            ((poetry("^3.13.0rc1"),), "3.13.0"),
            ((poetry("^3.8"),), "3.8"),
            ((poetry("~2.7 || ^3.6"),), "2.7"),
            ((poetry("^3.8"), requirement(">=3.8")), "3.8"),
            ((poetry("~3.8"),), "3.8"),
            ((poetry("^3.8"), pin("3.9.2")), "3.9.2"),
            ((poetry("<3.9"),), "3.8"),
            # Poetry requires its own constraint to be a subset of requires-python.
            ((poetry(">=3.12,<3.14"), requirement(">=3.10")), "3.12"),
        )
        for evidence, expected in cases:
            with self.subTest(evidence=evidence):
                result = resolve_builtin(ToolEvidence("python", evidence))
                self.assertEqual(result.request, expected)
                self.assertEqual(result.diagnostics, ())
                self.assertEqual(result.conflict, ())

    def test_reports_unusable_poetry_constraints(self) -> None:
        cases = {
            "invalid": ("foo", "3.x", "^3.11.*", "^", "^3.11 ||", "3.10 - 3.12"),
            "unsupported": ("<>3.9", "^3.13rc1", "3.11-dev", "^3.11.2.1", "^3.11 || 3.9.0.post1"),
        }
        for kind, values in cases.items():
            for value in values:
                with self.subTest(value=value):
                    result = resolve_builtin(ToolEvidence("python", (poetry(value), pin("3.12"))))
                    self.assertEqual(result.request, "3.12")
                    self.assertTrue(result.diagnostics[0].message.startswith(f"{kind} version declaration"))

    def test_poetry_constraint_ranks_with_the_manifest(self) -> None:
        set_aside = resolve_builtin(ToolEvidence("python", (poetry("~3.12"), pin("3.13"))))
        self.assertEqual(set_aside.request, "3.12")
        self.assertEqual(set_aside.diagnostics[0].ignored, (pin("3.13"),))

        conflict = resolve_builtin(ToolEvidence("python", (poetry("~3.11", "old"), requirement(">=3.12", "new"))))
        self.assertIsNone(conflict.request)
        self.assertEqual([choice.request for choice in conflict.choices], ["3.12", "3.11"])

    def test_prerelease_selection(self) -> None:
        rc_range = requirement(">=3.15.0rc1,<3.16")
        cases = (
            ((rc_range,), "3.15.0"),
            ((rc_range, pin("3.15.0rc1")), "3.15.0rc1"),
            ((rc_range, pin("3.13.7")), "3.15.0"),
            ((requirement(">=3.14,<3.16"), pin("3.15.0rc1")), "3.15.0rc1"),
            ((requirement("==3.15.0rc1"),), "3.15.0rc1"),
            ((requirement(">=3.15.0rc1,<3.15.0rc3,!=3.15.0rc1"),), "3.15.0rc2"),
            ((requirement(">3.15.0b2,<3.15.0rc1"),), "3.15.0b3"),
            ((requirement("~=3.15.0a1"),), "3.15.0"),
            ((requirement(">=3.15.0rc1,<3.15.0"),), "latest"),
        )
        for evidence, expected in cases:
            with self.subTest(evidence=evidence):
                result = resolve_builtin(ToolEvidence("python", evidence))
                self.assertEqual(result.request, expected)
        result = resolve_builtin(ToolEvidence("python", (rc_range, pin("3.13.7"))))
        self.assertEqual(result.diagnostics[0].ignored, (pin("3.13.7"),))

    def test_intersects_many_exclusions_with_one_visit_per_sorted_boundary(self) -> None:
        exclusions = [f"!=3.12.{patch}" for patch in range(999, 0, -2)]
        bounds = (">=3.12.0", "<=3.12.999")
        single_file = (requirement(",".join((*bounds, *exclusions))),)
        many_files = (
            requirement(",".join(bounds)),
            *(requirement(clause, str(index)) for index, clause in enumerate(exclusions)),
        )
        for evidence in (single_file, many_files):
            result = resolve_builtin(ToolEvidence("python", evidence))
            self.assertEqual(result.request, "3.12.998")
        events = [((3, 12, patch, 3, 0), 1 if patch % 2 == 0 else -1) for patch in range(1000)]
        visited = []

        def boundaries():
            for event in events:
                visited.append(event[0])
                yield event

        self.assertEqual(len(_sweep(boundaries(), 1)), 500)
        self.assertEqual(visited, [event[0] for event in events])

    def test_uses_latest_without_version_evidence(self) -> None:
        for tool in ("python", "uv"):
            with self.subTest(tool=tool):
                result = resolve_builtin(ToolEvidence(tool, (Evidence(("uv.lock",)),)))
                self.assertEqual(result.request, "latest")
                self.assertEqual(result.diagnostics, ())

    def test_uses_latest_when_all_declarations_are_unusable(self) -> None:
        cases = (
            (pin("pypy3.11"),),
            (pin("3.13."),),
            (requirement("~=3"),),
            (requirement(">=3.12.*"),),
            (requirement("===3.12"),),
        )
        for evidence in cases:
            with self.subTest(evidence=evidence):
                result = resolve_builtin(ToolEvidence("python", evidence))
                self.assertEqual(result.request, "latest")
                self.assertEqual(result.diagnostics[-1].evidence, (evidence[-1],))
                self.assertIn("no usable version declarations", result.diagnostics[-1].message)
                self.assertEqual(result.conflict, ())

    def test_keeps_supported_pin_with_invalid_or_unsupported_manifest(self) -> None:
        for value, kind in (("banana", "invalid"), (">=3.15.0.dev1,<3.16", "unsupported")):
            with self.subTest(value=value):
                manifest = requirement(value)
                result = resolve_builtin(ToolEvidence("python", (manifest, pin("3.13.7"))))
                self.assertEqual(result.request, "3.13.7")
                self.assertEqual(result.diagnostics[0].evidence, (manifest,))
                self.assertIn(f"{kind} version declaration", result.diagnostics[0].message)

    def test_unrepresentable_highest_tier_retry_warns_and_uses_latest(self) -> None:
        result = resolve_builtin(
            ToolEvidence(
                "python",
                (
                    pin("3.13.7"),
                    requirement(">=3.12,<3.13,!=3.12.4"),
                    requirement(">=3.12.2,<3.13", "nested"),
                ),
            )
        )
        self.assertEqual(result.request, "latest")
        self.assertIn("conflicting declarations", result.diagnostics[0].message)
        self.assertIn("constraints yield no usable request", result.diagnostics[1].message)

    def test_pairwise_overlap_does_not_resolve_the_full_set(self) -> None:
        evidence = (
            requirement(">=3.12.0,<=3.12.1", "a"),
            requirement(">=3.12.1,<=3.12.3", "b"),
            requirement(">=3.12.0,<=3.12.2,!=3.12.1", "c"),
        )
        for pair, expected in zip(combinations(evidence, 2), ("3.12.1", "3.12.0", "3.12.2"), strict=True):
            self.assertEqual(resolve_builtin(ToolEvidence("python", pair)).request, expected)
        for observations in (evidence, evidence[::-1]):
            result = resolve_builtin(ToolEvidence("python", observations))
            self.assertIsNone(result.request)
            self.assertEqual(
                result.choices,
                tuple(
                    VersionChoice(request, (item,))
                    for request, item in zip(("3.12.1", "3.12.3", "3.12.2"), evidence, strict=True)
                ),
            )

    def test_ignores_unsupported_lower_priority_declaration(self) -> None:
        unsupported = pin("3.15.0.dev1")
        result = resolve_builtin(ToolEvidence("python", (unsupported, requirement(">=3.13,<3.14"))))
        self.assertEqual(result.request, "3.13")
        self.assertEqual(result.diagnostics[0].evidence, (unsupported,))

    def test_warns_when_supported_constraints_yield_no_request(self) -> None:
        for value in ("<4.0", "!=3.13.*", "!=3.13.0rc1", ">=3.13.4,!=3.13.7"):
            with self.subTest(value=value):
                evidence = requirement(value)
                result = resolve_builtin(ToolEvidence("python", (evidence,)))
                self.assertEqual(result.request, "latest")
                self.assertEqual(result.diagnostics[0].evidence, (evidence,))
                self.assertIn("no usable request", result.diagnostics[0].message)

    def test_conflict_uses_highest_tier_without_lower_pins(self) -> None:
        manifest = requirement(">=3.13,<3.14")
        agreeing_pin = pin("3.13.7")
        conflicting_pin = pin("3.12.8", "examples", "legacy")
        agreed = resolve_builtin(ToolEvidence("python", (manifest, agreeing_pin, pin("3.13", "examples"))))
        self.assertEqual(agreed.request, "3.13.7")
        for evidence in ((manifest, conflicting_pin), (manifest, agreeing_pin, conflicting_pin)):
            with self.subTest(evidence=evidence):
                result = resolve_builtin(ToolEvidence("python", evidence))
                self.assertEqual(result.request, "3.13")
                self.assertEqual(result.diagnostics[0].evidence, (manifest,))
                self.assertEqual(result.diagnostics[0].ignored, evidence[1:])

    def test_conflict_groups_identical_requests_in_path_order(self) -> None:
        legacy = requirement(">=3.12,<3.13", "examples", "legacy")
        api = requirement(">=3.13,<3.14", "packages", "api")
        worker = requirement(">=3.13,<3.14", "packages", "worker")
        result = resolve_builtin(ToolEvidence("python", (worker, legacy, api)))
        self.assertIsNone(result.request)
        self.assertEqual(result.conflict, (legacy, api, worker))
        self.assertEqual(result.choices, (VersionChoice("3.12", (legacy,)), VersionChoice("3.13", (api, worker))))

    def test_request_breaks_ties_between_choices_with_the_same_path_and_field(self) -> None:
        def extract(*_):
            return None

        a = VersionSource("a", Selector(filename="versions.txt"), extract, lambda _: "z-request")
        b = VersionSource("b", Selector(filename="versions.txt"), extract, lambda _: "a-request")
        operations = VersionOperations(
            lambda values: values[0] if len(set(values)) == 1 else None, lambda value, _: value
        )
        entries = (
            Evidence(("versions.txt",), ("version",), "a", ("fixture", "a")),
            Evidence(("versions.txt",), ("version",), "z", ("fixture", "b")),
        )
        for tier, observations in (((a, b), entries), ((b, a), entries[::-1])):
            policy = InstallationPolicy(lambda _: True, (tier,), operations)
            result = resolve_tool(ToolEvidence("fixture", observations), policy)
            self.assertEqual(
                result.choices, (VersionChoice("a-request", entries[1:]), VersionChoice("z-request", entries[:1]))
            )

    def test_reports_conflict_with_no_usable_individual_candidate(self) -> None:
        manifest = requirement(">=3.13.4,<3.13.8,!=3.13.*")
        result = resolve_builtin(ToolEvidence("python", (manifest,)))
        self.assertEqual(result.request, "latest")
        self.assertEqual(result.conflict, (manifest,))
        self.assertEqual(result.choices, ())
        self.assertIn("no usable candidate", result.diagnostics[-1].message)
