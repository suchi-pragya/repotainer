import unittest
from itertools import combinations

from repotainer.detection.model import (
    Evidence,
    InstallationPolicy,
    Selector,
    ToolEvidence,
    VersionOperations,
    VersionSource,
)
from repotainer.version_resolution import VersionChoice, resolve_tool
from tests.support import pin, requirement, resolve_builtin


class VersionResolutionTests(unittest.TestCase):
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
