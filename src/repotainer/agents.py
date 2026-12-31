"""Command-line AI agents that the wizard can add, and the repository files that point to them."""

from dataclasses import dataclass

from repotainer.detection.model import Evidence, RelativePath, ToolEvidence
from repotainer.scanning.inventory import Inventory


@dataclass(frozen=True, slots=True)
class Agent:
    """An agent and its Mise request. Signs are paths from the scan root, and folders end with a slash."""

    id: str
    label: str
    signs: tuple[str, ...]
    needs_node: bool = False
    # Extra Mise options, written after the version in an inline table.
    options: str = ""


AGENTS = (
    Agent(
        "antigravity-cli",
        "Antigravity CLI",
        ("GEMINI.md", ".agents/rules/", ".agents/hooks.json", ".agents/mcp_config.json"),
    ),
    Agent("claude", "Claude Code", ("CLAUDE.md", ".claude/")),
    Agent("codex", "Codex", (".codex/",)),
    # The other Copilot files in .github are also used by editors and by GitHub itself.
    Agent("copilot", "Copilot CLI", (".github/copilot/settings.json",)),
    Agent(
        "gemini-cli",
        "Gemini CLI",
        # The rest of .gemini can belong to Google's review bot on GitHub.
        (".gemini/settings.json", ".gemini/commands/", ".gemini/skills/", ".geminiignore"),
        needs_node=True,
        # Compiling its optional terminal library fails in the generated container.
        options="allow_builds = []",
    ),
    # Mise's own "bob" is an unrelated Neovim version manager.
    Agent("npm:@ibm/bob", "IBM Bob", (".bob/",), needs_node=True),
    Agent("kiro-cli", "Kiro CLI", (".kiro/",)),
    Agent("opencode", "OpenCode", ("opencode.json", "opencode.jsonc", ".opencode/")),
    Agent("pi", "Pi", (".pi/",)),
)

# These show that someone uses an AI agent, but not which one.
GENERAL_SIGNS = "ai-agents"
_GENERAL = ("AGENTS.md", ".agents/", ".github/copilot-instructions.md")

_OWNERS = {sign: agent.id for agent in AGENTS for sign in agent.signs} | dict.fromkeys(_GENERAL, GENERAL_SIGNS)


def find_agent_signs(inventory: Inventory) -> tuple[ToolEvidence, ...]:
    """Group the signs at the scan root by agent. Nothing is opened, and links count by their own name."""
    found: dict[str, list[RelativePath]] = {}
    for entry in inventory.entries:
        path = "/".join(entry.relative_path)
        if owner := _OWNERS.get(f"{path}/" if entry.kind == "directory" else path):
            found.setdefault(owner, []).append(entry.relative_path)
    for name in inventory.root_links:
        if owner := _OWNERS.get(name) or _OWNERS.get(f"{name}/"):
            found.setdefault(owner, []).append((name,))
    return tuple(ToolEvidence(owner, tuple(map(Evidence, sorted(paths)))) for owner, paths in sorted(found.items()))
