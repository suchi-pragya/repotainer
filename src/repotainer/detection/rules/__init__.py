from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from repotainer.detection.model import (
    LATEST,
    EntryReader,
    Evidence,
    EvidenceSharing,
    Rule,
    ToolDefinition,
    VersionSource,
)
from repotainer.detection.rules.bun import BUN_TOOL
from repotainer.detection.rules.dotnet import DOTNET_TOOL
from repotainer.detection.rules.go import GO_TOOL
from repotainer.detection.rules.gradle import GRADLE_TOOL
from repotainer.detection.rules.java import JAVA_TOOL
from repotainer.detection.rules.maven import MAVEN_TOOL
from repotainer.detection.rules.node import NODE_TOOL
from repotainer.detection.rules.pnpm import PNPM_TOOL
from repotainer.detection.rules.poetry import POETRY_TOOL
from repotainer.detection.rules.python import PYTHON_TOOL
from repotainer.detection.rules.rust import RUST_TOOL
from repotainer.detection.rules.uv import UV_TOOL
from repotainer.detection.rules.yarn import YARN_TOOL
from repotainer.scanning.inventory import InventoryEntry


def _version_rule(tool: str, source: VersionSource[Any]) -> Rule:
    def evaluate(entry: InventoryEntry, reader: EntryReader) -> tuple[tuple[str, Evidence], ...]:
        observation = source.extract(entry, reader)
        if observation is None:
            return ()
        return ((tool, replace(observation, source=(tool, source.id))),)

    return Rule(f"version:{tool!r}:{source.id!r}", (source.selector,), evaluate)


class ToolRegistry:
    """Compile the detection and installation views of the same tool definitions."""

    def __init__(self, definitions: Sequence[ToolDefinition]) -> None:
        self._tools: dict[str, ToolDefinition] = {}
        rules = []
        for tool in definitions:
            if not tool.id.strip() or tool.id in self._tools:
                raise ValueError(f"empty or duplicate tool ID: {tool.id!r}")
            if not tool.label.strip():
                raise ValueError(f"{tool.id}: expected a nonblank display label")
            self._tools[tool.id] = tool
            tool_rules = list(tool.presence)
            if (policy := tool.installation) is not None:
                if not policy.validate_request(LATEST):
                    raise ValueError(f"{tool.id}: policy must accept {LATEST!r}")
                if policy.tiers and (policy.versions is None or not all(policy.tiers)):
                    raise ValueError(f"{tool.id}: version tiers require sources and version operations")
                source_ids: set[str] = set()
                for tier in policy.tiers:
                    for source in tier:
                        if not source.id.strip() or source.id in source_ids:
                            raise ValueError(f"{tool.id}: empty or duplicate version source ID {source.id!r}")
                        source_ids.add(source.id)
                        tool_rules.append(_version_rule(tool.id, source))
            if tool.presence_from:
                if not tool_rules or tool_rules[0].evidence_sharing is not None:
                    raise ValueError(f"{tool.id}: presence sharing requires an available detection rule")
                tool_rules[0] = replace(tool_rules[0], evidence_sharing=EvidenceSharing(tool.id, tool.presence_from))
            rules.extend(tool_rules)
        self.rules = tuple(rules)

    def get(self, tool: str) -> ToolDefinition | None:
        return self._tools.get(tool)


BUILTIN_REGISTRY = ToolRegistry((
    PYTHON_TOOL,
    UV_TOOL,
    POETRY_TOOL,
    NODE_TOOL,
    PNPM_TOOL,
    YARN_TOOL,
    BUN_TOOL,
    GO_TOOL,
    RUST_TOOL,
    JAVA_TOOL,
    MAVEN_TOOL,
    GRADLE_TOOL,
    DOTNET_TOOL,
))
BUILTIN_RULES = BUILTIN_REGISTRY.rules
