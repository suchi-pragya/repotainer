# AI agent selection

- **Date:** 2026-12-31
- **Status:** Agreed in conversation on 2026-12-31, including the nine agents, `GEMINI.md` as a sign for Antigravity CLI, and adding agents with their own signs in unattended runs. No EGM review was held.
- **Implementation:** Implemented and [verified locally](#implementation-verification).

## Overview

When a repository shows signs of AI agent use, Repotainer asks which command-line agents to install in the Dev Container. A general sign, such as `AGENTS.md`, shows the list with nothing selected. A sign that belongs to one agent, such as `.claude/`, shows the same list with that agent already selected. The chosen agents are added to `mise.toml` as `latest`, next to the project's other tools. If an agent needs Node.js and the project does not already have it, Node.js is added too.

A repository without any of these signs gets no question, and its output does not change.

## Goals

- Detect agent use from files and folders at the scan root, without opening them.
- Ask one question that covers every supported agent, before `mise.toml` and the Dev Container files are planned.
- Give the same result in a dry run as in generation.

## Non-goals

- Signing in, API keys, or keeping a sign-in after the container is rebuilt.
- Editing agent settings, instruction files, skills, or MCP servers.
- Editor extensions and desktop apps.
- Agent versions other than `latest`.
- A command-line option to choose agents.

## Supported agents

| Agent | Command | Mise request | Needs Node.js | Selected when the scan root has |
| --- | --- | --- | --- | --- |
| Antigravity CLI | `agy` | `antigravity-cli` | No | `GEMINI.md`, `.agents/rules/`, `.agents/hooks.json`, or `.agents/mcp_config.json` |
| Claude Code | `claude` | `claude` | No | `CLAUDE.md` or `.claude/` |
| Codex | `codex` | `codex` | No | `.codex/` |
| Copilot CLI | `copilot` | `copilot` | No | `.github/copilot/settings.json` |
| Gemini CLI | `gemini` | `gemini-cli` with `allow_builds = []` | Yes | `.gemini/settings.json`, `.gemini/commands/`, `.gemini/skills/`, or `.geminiignore` |
| IBM Bob | `bob` | `npm:@ibm/bob` | Yes | `.bob/` |
| Kiro CLI | `kiro-cli` | `kiro-cli` | No | `.kiro/` |
| OpenCode | `opencode` | `opencode` | No | `opencode.json`, `opencode.jsonc`, or `.opencode/` |
| Pi | `pi` | `pi` | No | `.pi/` |

All nine installed and printed their version in the container that Repotainer generates. Mise's own `bob` is an unrelated Neovim version manager, so IBM Bob needs the full package name. If a repository has signs for several agents, all of them are selected.

`GEMINI.md` is also read by Gemini CLI and Copilot CLI. It selects only Antigravity CLI, because Google has moved individual users from Gemini CLI to Antigravity CLI. Gemini CLI stays in the list and is selected by its own files. [Announcement](https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/)

These general signs show the list without selecting anything:

| Sign | Why it does not name one agent |
| --- | --- |
| `AGENTS.md` | Read by all nine except Gemini CLI, which has to be configured to use it. |
| `.agents/` | Codex, Antigravity CLI, Gemini CLI, Pi, OpenCode, and others share `.agents/skills/`. |
| `.github/copilot-instructions.md` | Read by Copilot CLI, but also by Copilot in editors and on GitHub. |

## Research into the signs

### Method

On 2026-12-31, the official documentation was read for each agent. The root folders and `.gitignore` files of 960 public GitHub repositories were then read without cloning or running them: the 60 most-starred repositories with a recent push in each of 16 languages. Popular repositories are not typical, so the counts show which signs are common there, not how many people use an agent.

464 of the 960 had at least one sign from Claude Code, Codex, Gemini, OpenCode, Pi, Kiro, Cursor, or Copilot, or a general `AGENTS.md` or `.agents/`. 178 of those had only general signs.

### Signs of the offered agents

"Ignored" counts repositories whose root `.gitignore` excludes the whole file or folder. Those copies are personal and are not detected.

| Sign | Committed | Ignored | Points to |
| --- | --- | --- | --- |
| `AGENTS.md` | 385 | 26 | No single agent |
| `CLAUDE.md` | 184 | 42 | Claude Code. Others read it as a fallback. |
| `.claude/` | 133 | 159 | Claude Code. Others read `.claude/skills/`, the only content in 46 of the 133. |
| `.agents/` | 134 | 34 | No single agent |
| `.agents/rules/` | 3 | Not counted | Antigravity |
| `.agents/hooks.json` | 2 | Not counted | Antigravity |
| `.github/copilot-instructions.md` | 87 | 7 | Copilot, but not its CLI in particular |
| `.github/copilot/settings.json` | 5 | Not counted | Copilot CLI |
| `.codex/` | 22 | 46 | Codex |
| `.gemini/` | 16 | 11 | Mixed. See below. |
| `GEMINI.md` | 15 | 7 | Gemini CLI, Antigravity, or Copilot CLI |
| `.opencode/` | 13 | 15 | OpenCode |
| `opencode.json` or `opencode.jsonc` | 4 | 9 | OpenCode. Kilo Code also reads it as an older format. |
| `.pi/` | 8 | 5 | Pi |
| `.kiro/` | 5 | 9 | Kiro, either the editor or the CLI |
| `.bob/` | 0 | 3 | IBM Bob, either the editor or the CLI |

What this showed:

- **Codex** usually leaves only `AGENTS.md`. Where a project has a `.codex/` folder, it does belong to Codex.
- **`CLAUDE.md` is often a pointer.** About two thirds of the 184 only refer to `AGENTS.md`, and 34 are symbolic links. They still exist so that Claude Code works, so they count as a sign.
- **`.gemini/` has two owners.** Half of the 16 folders contain `config.yaml`, which configures Google's review bot on GitHub. Only the files that Gemini CLI itself uses count.
- **Folders are ignored more often than committed** for `.claude/`, `.codex/`, `.opencode/`, and `.kiro/`. A committed folder is therefore a deliberate choice by the project.

### Files that are not signs

- `.claude-plugin/` (50 repositories), `.codex-plugin/` (17), `.agents/plugins/marketplace.json` (26), and `gemini-extension.json` (11) mean that the repository publishes a plugin for an agent. They do not show that its developers use that agent.
- `.mcp.json` (17) is read by both Claude Code and Copilot CLI.
- `skills/` (77) can hold anything.

### Other agents checked

These can be added later as further entries. None had a sign of its own in more than 5 of the 960 repositories, apart from Cursor's.

| Agent | Own signs | Installs with Mise |
| --- | --- | --- |
| Grok Build | `.grok/` | Yes, `grok`. |
| Cursor CLI | None. `.cursor/` (25 repositories) is shared by the editor and Grok Build. | Yes, `cursor-cli`, but Cursor's CLI documentation now redirects to Grok Build. |
| Crush | `.crushrc`, `crushrc`, `.crush.json`, `crush.json` | Yes, `crush`. |
| Goose | `.goosehints` | Yes, from its GitHub releases. |
| Qwen Code | `.qwen/`, `QWEN.md` | Yes, with Node.js. |
| Kimi Code | `.kimi-code/` | Yes, with Node.js. |
| Factory Droid | `.factory/` | Yes, tested with Node.js. |
| Cline | `.cline/`, `.clinerules/`, shared with its editor extension | Yes, tested with Node.js. |
| Kilo Code | `.kilo/`, `kilo.json`, `kilo.jsonc` | Yes, tested with Node.js. |
| Auggie | `.augment/`, `.augment-guidelines`, shared with its editor extensions | Yes, tested with Node.js. |
| Junie | `.junie/`, shared with its editor plugin | Only an early-access build, from its GitHub releases. The npm package installs but does not start. |
| OpenHands | None confirmed | Yes, from its GitHub releases. |
| Amp | `.amp/` | Not with default settings. Mise's one-day waiting period for new releases rejects every version. |
| Mistral Vibe | Not confirmed | No. Mise picks a file without the `vibe` command. |
| Aider | `.aider.conf.yml`. Aider adds `.aider*` to `.gitignore` by default. | No. It needs `pipx` as well. |

### Sources

- Antigravity: [rules](https://www.antigravity.google/docs/rules-workflows), [hooks](https://www.antigravity.google/docs/hooks), [MCP](https://www.antigravity.google/docs/cli/mcp), [Gemini CLI migration](https://www.antigravity.google/docs/cli/gcli-migration)
- Claude Code: [memory](https://code.claude.com/docs/en/memory), [folder](https://code.claude.com/docs/en/claude-directory)
- Codex: [configuration](https://developers.openai.com/codex/config-advanced), [skills](https://developers.openai.com/codex/skills), [plugins](https://developers.openai.com/codex/plugins/build)
- Copilot CLI: [configuration](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-config-dir-reference), [instructions](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-custom-instructions)
- Gemini: [CLI configuration](https://github.com/google-gemini/gemini-cli/blob/main/docs/reference/configuration.md), [CLI skills](https://geminicli.com/docs/cli/skills/), [GitHub review bot](https://developers.google.com/gemini-code-assist/docs/customize-gemini-behavior-github)
- IBM Bob: [rules](https://bob.ibm.com/docs/shell/configuration/bobshell-custom-rules), [installation](https://bob.ibm.com/docs/shell/getting-started/install-and-setup)
- Kiro: [configuration](https://kiro.dev/docs/configuration/), [steering](https://kiro.dev/docs/steering/)
- OpenCode: [configuration](https://opencode.ai/docs/config/), [instructions](https://opencode.ai/docs/instructions)
- Pi: [configuration](https://pi.dev/docs/latest/configuration), [skills](https://pi.dev/docs/latest/skills)
- Others: [Grok Build](https://docs.x.ai/build/features/project-rules), [Crush](https://crush.charm.land/configuration/index), [Goose](https://goose-docs.ai/docs/guides/context-engineering/using-goosehints), [Qwen Code](https://github.com/QwenLM/qwen-code/blob/main/docs/users/configuration/settings.md), [Kimi Code](https://github.com/MoonshotAI/kimi-code), [Factory Droid](https://docs.factory.ai/cli/configuration/skills), [Cline](https://docs.cline.bot/getting-started/config), [Kilo Code](https://kilo.ai/docs/code-with-ai/platforms/cli), [Auggie](https://docs.augmentcode.com/cli/rules), [Junie](https://junie.jetbrains.com/docs/guidelines-and-memory.html), [Amp](https://ampcode.com/docs/cli/settings), [Aider](https://aider.chat/docs/config/aider_conf.html)

## Detection rules

- Signs count only at the scan root. The agent is installed for the whole container, and nested copies are often examples, templates, or test data.
- Names are matched exactly, including whether the sign is a file or a folder.
- Existing scan rules still apply. A `.claude/` folder listed in `.gitignore` is not seen, so personal settings do not count as a project choice.
- A symbolic link at the scan root counts by its own name and is not followed. Without this, Repotainer would miss Claude Code in 20 of the 237 sampled repositories that support it.

Signs appear in the evidence report like other evidence. General signs are grouped under `ai-agents`.

## Order of questions

```text
Scan (confirm a large inventory if required)
    → Detect and report evidence
    → Choose unresolved versions
    → Choose AI agents            (new, only when a sign was found)
    → Plan the four files
    → Approve Dev Container → Approve Mise
    → Write, or print the dry-run report
```

The version questions come first because they concern what the project needs to run. Agents come next because the answer changes `mise.toml`, so it must be known before the files are planned and before the approval Preview can show them.

## The question

```text
Which AI agents should the Dev Container include?
Found CLAUDE.md, .claude
  [ ] Antigravity CLI
› [x] Claude Code
  [ ] Codex
  [ ] Copilot CLI
  [ ] Gemini CLI (adds Node.js)
  [ ] IBM Bob (adds Node.js)
  [ ] Kiro CLI
  [ ] OpenCode
  [ ] Pi
↑/↓ Move · Space Select · Enter Confirm · q Quit
```

- The list is always complete and in the same order. Only the selection marks change.
- Enter confirms the marked agents. Confirming with nothing marked installs none.
- "adds Node.js" appears only if the project does not already have Node.js.
- The answer is recorded in one line, such as `Selected AI agents: Claude Code` or `No AI agents selected`.
- `q`, Ctrl+C, and end of input behave as they do at the version question: no files are written and the exit status is `2`.
- Terminals that cannot redraw show a numbered list with the same marks. The user types the numbers to install, such as `2 3`, or `none`. A blank answer keeps the marked agents. An invalid answer repeats the question.

This needs a new multiple-choice prompt in [`terminal.py`](../../src/repotainer/terminal.py), because the current picker accepts one choice.

## Installation

Each chosen agent becomes one line in `mise.toml`:

```toml
[tools]
claude = "latest"
codex = "latest"
python = "3.13"
```

The generated `setup.sh` already runs `mise install`, so the Dev Container templates do not change. The request is always `latest`, which Mise resolves when the container is created.

### Node.js for agents that need it

Gemini CLI and IBM Bob run on Node.js. If either is chosen and Node.js is not already requested, Repotainer adds it with a comment:

```toml
[tools]
gemini-cli = { version = "latest", allow_builds = [] }
go = "1.25"
# Added because Gemini CLI needs Node.js.
node = "latest"
```

If the project already requests Node.js, that version stays and no comment is added. Repotainer does not check whether it is new enough. IBM Bob needs Node.js 22.15 or later, and did not start with 20.

Gemini CLI needs `allow_builds = []`. With Mise's default settings, its installation tries to compile an optional terminal library and fails in the generated container.

### Existing `mise.toml`

If `mise.toml` already exists, the agents are part of its proposed replacement. Declining that replacement leaves the file unchanged and installs no new agents. An agent listed only in the existing file is lost on replacement unless it is selected, as with any other tool today.

## Dry run and unattended runs

| Run | Behavior |
| --- | --- |
| `--dry-run` in a terminal | Asks the same question. The proposed `mise.toml` shows the chosen agents. Nothing is written or installed. |
| No interactive terminal | Asks nothing and acts as if the user pressed Enter. Agents with a specific sign are added, and a general sign adds nothing. |
| `--dry-run` without a terminal | The same result as an unattended run, shown without writing. |

An unattended run reports what it did on stderr, for example `AI agents added from repository signs: Claude Code`, or `AI agent use found, but no specific agent. None added.` Agents never cause an unattended run to stop or change its exit status.

As with other prompts, stdin and stderr must both be terminals. Redirecting stdout alone keeps the question.

## Code changes

| File | Change |
| --- | --- |
| `src/repotainer/agents.py` (new) | The nine agents, their signs, whether each needs Node.js, the general signs, and the matching. |
| `src/repotainer/scanning/` | Record the names of symbolic links at the scan root without following them. |
| `src/repotainer/scaffold.py` | Write the agents, the Gemini CLI option, and the Node.js comment. Recognize agents in the summary of an existing `mise.toml`. |
| `src/repotainer/commands/main.py` | Add the signs to the evidence report, ask the question, and pass the answer to the scaffold plan. |
| `src/repotainer/terminal.py` | The multiple-choice prompt and its typed form. |
| `tests/` | `tests/cli/test_agents.py`, plus pseudoterminal and inventory cases. |
| README, website, [CLI wizard](cli-wizard.md), [CLI dry run](cli-dry-run.md), [Repository inspection](repository-inspection.md) | Describe the question and the supported agents. |

Agents are kept out of the tool registry. Registered tools are requested whenever they are detected, and an agent is only offered.

## Alternatives considered

| Alternative | Why not |
| --- | --- |
| Install agents through Dev Container Features | Claude Code has an official Feature, but this would need a second install path and a source to choose for every other agent. Mise covers all nine in the file Repotainer already generates. |
| Run each vendor's install script from `setup.sh` | Adds a script to maintain for each agent and changes a template that is now the same for every project. |
| Install agents with specific signs without asking | A folder can be left over, and Kiro's folder may come from its editor. The question costs one key press. |
| Add no agents in unattended runs | Safer for automated runs, but the result would differ from accepting the question's default. |
| Always ask, even without a sign | Adds a question to every run for projects that show no interest in agents. |
| Look for signs in every folder | Finds agents set up in one package of a monorepo, but also matches templates and test data. |

## Trade-offs

- Folder names and product names change. Each agent's signs need an edit when its vendor renames something. The names are kept in one file.
- `latest` can differ between two container builds.
- If an agent fails to download, `mise install` fails and so does the container's setup step, even though the project does not need the agent to run.
- Agents are large. Installed sizes ranged from about 126 MB for Pi to 493 MB for Codex.
- Mise lists no checksum or signature check for Antigravity CLI.
- Users sign in inside the container, and may have to do so again after a rebuild.

## Implementation verification

Verified on 2026-12-31 in the uncommitted working tree based on `47f4770b`, on Linux x64.

- The full suite ran 231 tests, with the Windows junction test skipped. All others passed. [Agent tests](../../tests/cli/test_agents.py) cover every sign, shared and ignored files, links, typed answers, Node.js, unattended runs, dry-run parity, question order, and cancelling. [Terminal tests](../../tests/cli/test_terminal.py) use the marks with real key presses at 80 and 40 columns, and the typed form at 25.
- The Dev Containers CLI 0.93.0 built and started three sample projects, and each agent's version command ran inside. For Copilot CLI, only its first-start message was captured there. It printed version 1.0.129 in a separate container. The projects were:
  - A Go project with a sign for every agent. All nine agents installed next to Go 1.25.14, with Node.js 26.15.1 added by the comment rule. The installed tools took 2.7 GB.
  - A Python project with `CLAUDE.md` linked to `AGENTS.md`. It got Claude Code 2.1.358 and Python 3.13.18.
  - A project with `.nvmrc` 22 and a `.bob/` folder. IBM Bob 2.2.0 ran with Node.js 22.24.0, and no comment was added.
- Before the implementation, separate containers showed why two details are needed. IBM Bob failed without Node.js and with Node.js 20.20.2. Gemini CLI failed to install with Mise's default settings, with and without Node.js, and worked with `allow_builds = []`.

Nobody signed in to an agent or gave it a task. ARM computers and VS Code were not tested.
