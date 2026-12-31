"""The AI agent question: which files point to an agent, and what each answer writes."""

import tomllib
from unittest.mock import patch

from typer.testing import Result

from repotainer.agents import AGENTS, find_agent_signs
from repotainer.cli import app
from tests.support import CliTestCase

LABELS = [agent.label for agent in AGENTS]
QUESTION = "Which AI agents should the Dev Container include?"


class AgentTests(CliTestCase):
    def signs(self) -> dict[str, list[str]]:
        return {
            found.tool: ["/".join(item.path) for item in found.evidence] for found in find_agent_signs(self.inventory())
        }

    def add(self, sign: str) -> None:
        self.write(f"{sign}keep" if sign.endswith("/") else sign)

    def clear(self) -> None:
        for path in sorted(self.root.rglob("*"), reverse=True):
            path.unlink() if path.is_file() or path.is_symlink() else path.rmdir()

    def ask(self, answers: str, *args: str) -> Result:
        with patch("repotainer.commands.main._can_prompt", return_value=True):
            return self.runner.invoke(app, [*args, str(self.root)], input=answers)

    def mise(self) -> str:
        return (self.root / "mise.toml").read_text(encoding="utf-8")

    def test_each_sign_points_to_its_agent(self) -> None:
        for agent in AGENTS:
            for sign in agent.signs:
                with self.subTest(sign=sign):
                    self.clear()
                    self.add(sign)
                    self.assertEqual(self.signs()[agent.id], [sign.rstrip("/")])
                    self.assertLessEqual(set(self.signs()), {agent.id, "ai-agents"})

    def test_shared_files_name_no_agent(self) -> None:
        for sign in ("AGENTS.md", ".agents/skills/", ".github/copilot-instructions.md"):
            with self.subTest(sign=sign):
                self.clear()
                self.add(sign)
                self.assertEqual(set(self.signs()), {"ai-agents"})

    def test_other_files_are_not_signs(self) -> None:
        for sign in (
            "docs/AGENTS.md",
            "packages/app/.claude/",
            "claude.md",
            ".claude-plugin/",
            ".gemini/config.yaml",
            ".mcp.json",
            "CLAUDE.md/",
        ):
            with self.subTest(sign=sign):
                self.clear()
                self.add(sign)
                self.assertEqual(self.signs(), {})

    def test_ignored_signs_do_not_count(self) -> None:
        self.write(".gitignore", ".claude/\nCLAUDE.md\n")
        self.add(".claude/")
        self.add("CLAUDE.md")
        self.assertEqual(self.signs(), {})

    def test_links_at_the_root_count_by_name(self) -> None:
        self.add("AGENTS.md")
        try:
            (self.root / "CLAUDE.md").symlink_to("AGENTS.md")
            (self.root / ".codex").symlink_to(self.root / "missing", target_is_directory=True)
            (self.root / ".pi").symlink_to(self.root / "missing")
        except OSError as error:
            self.skipTest(str(error))
        self.write(".gitignore", ".pi\n")
        self.assertEqual(self.signs(), {"ai-agents": ["AGENTS.md"], "claude": ["CLAUDE.md"], "codex": [".codex"]})

    def test_no_signs_means_no_question(self) -> None:
        self.write(".python-version", "3.13\n")
        result = self.ask("")
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertNotIn("AI agent", result.output)
        self.assertEqual(self.mise(), '[tools]\npython = "3.13"\n')

    def test_general_sign_offers_every_agent_unmarked(self) -> None:
        self.add("AGENTS.md")
        result = self.ask("\n")
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn(QUESTION, result.stderr)
        for number, label in enumerate(LABELS, 1):
            self.assertIn(f"  [ ] {number}. {label}", result.stderr)
        self.assertNotIn("[x]", result.stderr)
        self.assertIn("No AI agents selected", result.stderr)
        self.assertEqual(self.mise(), "[tools]\n")

    def test_specific_signs_are_marked_and_kept_by_a_blank_answer(self) -> None:
        self.add("GEMINI.md")
        self.add(".claude/")
        result = self.ask("\n")
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Found .claude, GEMINI.md", result.stderr)
        self.assertEqual(result.stderr.count("[x]"), 2)
        self.assertIn("Selected AI agents: Antigravity CLI, Claude Code", result.stderr)
        self.assertEqual(self.mise(), '[tools]\nantigravity-cli = "latest"\nclaude = "latest"\n')

    def test_typed_answers_replace_the_marks(self) -> None:
        codex, pi = LABELS.index("Codex") + 1, LABELS.index("Pi") + 1
        both = {"codex": "latest", "pi": "latest"}
        for answer, expected in (
            (f"{codex} {pi}", both),
            (f"{pi},{codex}", both),
            ("none", {}),
            (f"0\nx\n{pi}", {"pi": "latest"}),
        ):
            with self.subTest(answer=answer):
                self.clear()
                self.add("CLAUDE.md")
                result = self.ask(answer + "\n")
                self.assertEqual(result.exit_code, 0, result.output)
                self.assertEqual(tomllib.loads(self.mise())["tools"], expected)
                self.assertEqual(
                    result.stderr.count(f"Enter numbers from 1 to {len(LABELS)}, or none."), answer.count("\n")
                )

    def test_agents_that_need_node_add_it_with_a_reason(self) -> None:
        self.add(".bob/")
        result = self.ask("\n")
        self.assertIn("IBM Bob (adds Node.js)", result.stderr)
        self.assertEqual(
            self.mise(),
            '[tools]\n# Added because IBM Bob needs Node.js.\nnode = "latest"\n"npm:@ibm/bob" = "latest"\n',
        )
        self.clear()
        self.add(".bob/")
        self.add(".geminiignore")
        self.ask("\n")
        self.assertIn("# Added because Gemini CLI and IBM Bob need Node.js.\n", self.mise())
        self.assertEqual(
            tomllib.loads(self.mise())["tools"],
            {
                "gemini-cli": {"version": "latest", "allow_builds": []},
                "node": "latest",
                "npm:@ibm/bob": "latest",
            },
        )

    def test_the_project_version_of_node_is_kept(self) -> None:
        self.write(".nvmrc", "20\n")
        self.add(".bob/")
        result = self.ask("\n")
        self.assertNotIn("adds Node.js", result.stderr)
        self.assertEqual(self.mise(), '[tools]\nnode = "20"\n"npm:@ibm/bob" = "latest"\n')

    def test_unattended_runs_add_only_agents_with_their_own_signs(self) -> None:
        for sign, expected, message in (
            (".codex/", {"codex": "latest"}, "AI agents added from repository signs: Codex"),
            ("AGENTS.md", {}, "AI agent use found, but no specific agent. None added."),
        ):
            with self.subTest(sign=sign):
                self.clear()
                self.add(sign)
                preview = self._preview_files(self._invoke_dry_run(self.root))
                result, tools = self.generate()
                self.assertEqual(tools, expected)
                self.assertIn(message, result.stderr)
                self.assertNotIn(QUESTION, result.stderr)
                proposed = next(content for path, (_, content) in preview.items() if path.name == "mise.toml")
                self.assertEqual(proposed.decode(), self.mise())

    def test_dry_run_asks_and_matches_generation(self) -> None:
        self.add("AGENTS.md")
        with patch("repotainer.commands.main._can_prompt", return_value=True):
            preview = self._preview_files(self._invoke_dry_run(self.root, answers="5 2\n"))
            self._assert_generation_matches_preview(self.root, preview, answers="5 2\n")

    def test_versions_come_first_and_replacement_last(self) -> None:
        self.write_manifest_conflict(self.root)
        self.write("mise.toml", '[tools]\nclaude = "latest"\n')
        self.add("CLAUDE.md")
        result = self.ask("1\n\nno\n")
        self.assertEqual(result.exit_code, 0, result.output)
        order = [result.stderr.index(text) for text in ("Choose a Python version", QUESTION, "Replace existing Mise")]
        self.assertEqual(order, sorted(order))
        self.assertIn("Current Mise request: 'claude' = \"latest\"", result.stderr)
        self.assertEqual(self.mise(), '[tools]\nclaude = "latest"\n')

    def test_leaving_the_question_writes_nothing(self) -> None:
        self.add("AGENTS.md")
        before = self._project_tree(self.root)
        for answer, message in (("q\n", "Wizard cancelled"), ("", "Scaffold selection cancelled")):
            with self.subTest(message=message):
                result = self.ask(answer)
                self.assertEqual(result.exit_code, 2, result.output)
                self.assertIn(message, result.stderr)
                self.assertEqual(self._project_tree(self.root), before)
