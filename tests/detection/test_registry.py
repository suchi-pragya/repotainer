from repotainer.detection import ToolRegistry, detect
from repotainer.detection.model import (
    EntryReader,
    Evidence,
    InstallationPolicy,
    Selector,
    ToolDefinition,
    VersionOperations,
    VersionSource,
)
from repotainer.scanning.inventory import InventoryEntry
from repotainer.version_resolution import resolve_tool
from tests.support import ProjectTestCase


class RegistryTests(ProjectTestCase):
    def test_registry_validates_labels_fallbacks_and_source_assignments(self) -> None:
        def extract(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
            return None

        version_source = VersionSource("pin", Selector(filename="version.txt"), extract, str)
        operations = VersionOperations(lambda constraints: constraints[0], lambda constraint, _: constraint)
        duplicated = InstallationPolicy(lambda _: True, ((version_source,), (version_source,)), operations)
        without_operations = InstallationPolicy(lambda _: True, ((version_source,),))
        empty_tier = InstallationPolicy(lambda _: True, ((),), operations)
        for definition, message in (
            (ToolDefinition(" ", "X"), "empty or duplicate tool ID"),
            (ToolDefinition("x", " "), "nonblank display label"),
            (ToolDefinition("x", "X", installation=without_operations), "require sources and version operations"),
            (ToolDefinition("x", "X", installation=empty_tier), "require sources and version operations"),
            (ToolDefinition("x", "X", presence_from=("y",)), "presence sharing requires"),
            (ToolDefinition("x", "X", installation=InstallationPolicy(lambda _: False)), "policy must accept"),
            (ToolDefinition("x", "X", installation=duplicated), "duplicate version source ID"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                ToolRegistry((definition,))
        tool = ToolDefinition("x", "X")
        with self.assertRaisesRegex(ValueError, "empty or duplicate tool ID"):
            ToolRegistry((tool, tool))

    def test_colliding_local_source_ids_keep_their_owner_when_shared(self) -> None:
        self.write("shared.txt")
        operations = VersionOperations(lambda constraints: constraints[0], lambda constraint, _: constraint)

        def definition(name: str, presence_from: tuple[str, ...] = ()) -> ToolDefinition:
            def extract(entry: InventoryEntry, reader: EntryReader) -> Evidence:
                return Evidence(entry.relative_path, value=f"{name}-version")

            version_source = VersionSource("same-id", Selector(filename="shared.txt"), extract, str)
            policy = InstallationPolicy(
                lambda value: value in {"latest", f"{name}-version"}, ((version_source,),), operations
            )
            return ToolDefinition(name, name, presence_from=presence_from, installation=policy)

        owner = definition("owner")
        receiver = definition("receiver", ("owner",))
        expected_shared = Evidence(("shared.txt",), value="owner-version", source=("owner", "same-id"))
        results = []
        for definitions in ((owner, receiver), (receiver, owner)):
            registry = ToolRegistry(definitions)
            result = detect(self.inventory(), registry.rules)
            results.append(result)
            owner_evidence, receiver_evidence = result.tools
            self.assertEqual(owner_evidence.evidence, (expected_shared,))
            self.assertIn(expected_shared, receiver_evidence.evidence)
            for tool, evidence in zip((owner, receiver), result.tools, strict=True):
                assert tool.installation is not None
                resolution = resolve_tool(evidence, tool.installation)
                self.assertEqual(resolution.request, f"{tool.id}-version")
                self.assertEqual(resolution.diagnostics, ())
        self.assertEqual(results[0], results[1])
