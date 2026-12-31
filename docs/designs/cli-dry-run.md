# Dry run for the Repotainer CLI

- Author: Suchi Pragya
- Review status: Author approved. All nine EGM review findings resolved.
- Implementation state: Implemented and [verified locally](#implementation-verification).
- Date: 2026-12-01

## Overview

`repotainer --dry-run [PATH]` rehearses scaffold generation for the selected directory. In a terminal, the developer answers the same version and replacement questions as during generation. The final report shows the effect of each answer and the full proposed contents of all four scaffold files. Dry run leaves the project untouched. It also asks the later [AI agent question](agent-selection.md#dry-run-and-unattended-runs).

## The problem

Repotainer already shows evidence, recommends tool versions, and asks for decisions where versions conflict or scaffold files already exist. Developers need a way to try those decisions on their own repositories and see the resulting files without writing them. This iteration focuses on the decisions and their output. It uses the existing generator to produce the proposed contents. [Current CLI behavior](repository-inspection.md#behavior-and-architecture)

## Goals

- Use the same directory selection, scan limits, evidence, version rules, and destination checks as normal generation.
- Show the scan root, the tool evidence, and the resulting tool requests. Ask the existing version-choice question when the resolver offers candidates. Acknowledge the selected version and use it in the proposed `mise.toml`.
- Ask independently for each replacement group. Any existing file in the Dev Container group triggers approval for that group. An existing `mise.toml` triggers its own approval. If the developer declines a group, mark every affected path `Skipped`, including missing files that required the same approval. Reserve `Skipped` for decisions the developer made.
- Print the full proposed contents of `.devcontainer/devcontainer.json`, `.devcontainer/Dockerfile`, `.devcontainer/setup.sh`, and `mise.toml` in a completed rehearsal, including proposals marked `Skipped`. Label approved actions `Would create` or `Would replace`. Report a blocked destination with the existing error behavior.
- Complete the preview without creating files, directories, or backups and without modifying existing project files. Use the existing confirmation before retaining entry 1,001. Approval lets the scan continue beyond that threshold. [Current approval and recovery rules](tool-version-resolution.md#review-and-approve-writes-after-scanning) · [Large-scan confirmation](repository-inventory.md#large-scans)
- Verify the output and project contents with disposable project directories for a fresh scaffold, independent approvals and skips, conflicting versions, and a blocked destination. [Existing CLI test setup](../../tests/cli/)

## Non-goals

- Full file diffs or machine-readable output.
- Changes to the default generation workflow, tool detection, version policy, or generated container setup.

## Critical user journeys

### Preview a fresh project

A developer runs `repotainer --dry-run ./project` on a directory with a compatible Python pin and a `uv.lock`. The initial scan output identifies the root. The final report shows four `Would create` proposals with their full contents, including the selected tool requests in the proposed `mise.toml`. The developer can run the normal command against the same project to create those files.

### Rehearse a version choice and partial approval

A developer runs dry run in a terminal on a project with conflicting Python manifests, an existing `.devcontainer/devcontainer.json`, and an existing `mise.toml`. They choose a Python version, decline the Dev Container group, and approve replacing `mise.toml`. The report marks the three Dev Container proposals `Skipped`, including the missing Dockerfile and setup script. It marks `mise.toml` `Would replace` and shows the chosen version in its full proposed contents. The project tree and file contents are identical before and after the run.

### Preview when approval is unavailable

A developer runs the same command without an interactive terminal and the inventory completes. If a version conflict has usable choices, the CLI reports them on stderr and exits with status `2` before printing a scaffold preview. Otherwise all four proposals appear, and any replacement group that needed approval is labeled `Approval unavailable`. [Current version decision policy](tool-version-rules.md#use-the-same-registry-through-scaffold-generation)

## Technical plan

### Share the decisions and proposed contents

Add `--dry-run` to the existing root command. With the same directory state, terminal availability, and answers, preview and generation must select the same tool versions and files. Both modes scan, detect evidence, resolve requests, check destinations, collect version choices, render the existing scaffold plan, and ask for replacement approvals in the same order. Branch to the preview after those decisions and before calling the writer. [Command flow](../../src/repotainer/commands/main.py)

```text
Scan and detect → Resolve versions → Check destinations → Collect version choices
  → Prepare the four proposals → Collect approvals → Select files
      ├─ --dry-run → Print all proposals with their outcomes
      └─ normal run → Write the selected proposals
```

Use the existing scaffold plan for both modes. Add a read-only group lookup on `ScaffoldPlan` that takes the Dev Container or Mise group and returns its planned `(path, bytes)` entries in plan order and a boolean indicating whether any path in that group already exists. The lookup uses the scaffold module's existing path definitions and the plan's existing-path snapshot. Use it both to decide whether to ask for approval and to select files. [Scaffold planner and writer](../../src/repotainer/scaffold.py)

The shared selector takes the plan and the existing `replace_devcontainer` and `replace_mise` flags. It returns a tuple of `(path, bytes)` entries in the original plan order. A group's entries are selected when the lookup says the group needs no approval or its replacement flag is true. Dry run uses this result to label proposals and uses the same planned bytes as the writer. `write_scaffold` keeps its signature and creates `.devcontainer` only when its directory identity was absent at inspection and the selected entries include a Dev Container file. Its backup, write-order, and rollback behavior stay part of normal generation.

### Report each outcome

Keep the scan root, inventory counts, and detector evidence, including declaration diagnostics, on stdout. After planning and approvals, render the four proposed files using the same file presentation as the interactive Preview. When stdout is redirected, append the four plain proposal blocks for byte-exact capture. The proposed `mise.toml` shows the final tool requests. Stderr carries recommendations, warnings, prompts, and any complete group preview requested during approval. Preview leaves the question unanswered and uses the same planned content as the final report. [CLI wizard](cli-wizard.md#reports-and-decisions)

Version and replacement prompts require both stdin and stderr to be terminals. Redirecting stdout alone allows those prompts to continue. The large-scan confirmation follows its existing input rules. [Current CLI output and exit behavior](repository-inspection.md#invariants-and-side-effects)

| Outcome | When it appears |
| --- | --- |
| `Would create` | The shared selection includes a destination that is absent. |
| `Would replace` | The shared selection includes an existing file after the user approves its group. |
| `Skipped` | The user declines the group. Apply this label to every proposal in the group and show its proposed content. |
| `Approval unavailable` | An existing file triggers a group approval and the CLI has no interactive terminal. Apply the current unattended preservation rule to the whole group. |

`Would create` and `Would replace` describe the actions selected for the observed project state and answers. Inspection assumes paths remain stable while the command reads them. A subsequent normal run checks the destinations again and exercises directory creation, backups, and file writes. Its success depends on the filesystem at that time.

A completed preview exits `0`, including when the developer declines one or both replacement groups. Declining a large scan exits `1`. Unavailable or interrupted scan confirmation, interrupted version or replacement input, and blocked destinations exit `2`. Destination metadata errors and bundled-template read errors also exit `2` and use the existing scaffold failure diagnostic on stderr. These early exits omit the completed four-file report. [Current exit behavior](repository-inspection.md#invariants-and-side-effects) · [Scaffold preparation](../../src/repotainer/scaffold.py)

## Alternatives considered

### Show pending decisions without asking

A read-only summary could list version candidates and flag the paths that need approval. It would require no answers about versions or replacements. The author chose to answer the actual prompts in dry run so they can see the `mise.toml` produced by a selected version and how their replacement choices affect the proposed files.

### Use normal generation on disposable projects

Running the normal command on temporary fixtures exercises the real prompts and lets a developer inspect generated files on disk. The author wants to rehearse the same choices on existing repositories, where writing files would change the project being evaluated. Disposable fixtures support verification of the feature, and dry run supports hands-on evaluation of existing repositories.

## Detailed implementation plan

| File | Action | Change |
| --- | --- | --- |
| [src/repotainer/scaffold.py](../../src/repotainer/scaffold.py) | Modify | Add the read-only group lookup and shared selection. Use the selection for directory creation, backups, and writes while preserving order and rollback behavior. |
| [src/repotainer/commands/main.py](../../src/repotainer/commands/main.py) | Modify | Use the group lookup for replacement prompts. Add `--dry-run` with help text. After handling version selection and replacement approval, render the preview from the plan and shared selection and return before `write_scaffold`. Use terminal availability to distinguish `Skipped` from `Approval unavailable` for withheld entries. |
| [tests/cli/](../../tests/cli/) | Modify | Extend the temporary-directory CLI tests with the existing `CliRunner` setup and terminal-availability patch. Check stdout, stderr, the writer boundary, and the fixture state. |
| [README.md](../../README.md) | Modify | Document the flag, normal prompts, full proposed file contents, and read-only behavior. |
| [docs/designs/repository-inspection.md](repository-inspection.md) | Modify | Document the CLI branch, output streams, and exit behavior. Link to this design. |
| `docs/designs/cli-dry-run.md` | Modify | Record the implementation state and checks actually run. |
| [docs/designs/SITEMAP.md](SITEMAP.md) | Modify | Update the indexed implementation state after verification. |

### Checkpoints

1. Extract group lookup and selection, then use them in the current prompt and writer. Run `uv run --locked python -m unittest discover -s tests` to check existing behavior before adding the flag.
2. Add the flag and preview, the regression tests, and the documentation changes. Run the full verification plan below.

### Preview block format

In the plain report, print `<outcome> <relative path>` on the header line, followed by `--- Begin proposed contents ---` on its own line. Print the planned UTF-8 payload as-is, then append exactly one framing newline before the `--- End proposed contents ---` line. Both delimiter lines are reserved for the report. The framing newline is present whether or not the payload ends with a newline. Use the planned payload directly so its indentation, blank lines, and final newline are visible in the block. End a successful preview with `Dry run complete. No files written.`

### Verification plan

In each dry-run case, snapshot the fixture's relative paths, entry types, and file bytes before and after, including hidden entries. Assert the snapshots match. In a completed dry run with an approved replacement, also patch the CLI's `write_scaffold` reference and assert zero calls. This checks the boundary even if a backup outside the fixture could be created and removed during the run.

Compare the preview's selected paths and contents against a normal run with matching input. Extract each selected payload from the preview by removing the delimiters and exactly one framing newline, with no whitespace trimming. Compare the payload's UTF-8 bytes with the file bytes, including the final newline. Check the framing with a payload that ends in a newline and one that ends without it. Verify that unselected paths stay unchanged or absent on the normal run.

| Fixture and inputs | Expected result |
| --- | --- |
| Fresh project with a compatible Python pin and manifest plus `uv.lock` | With an explicit path and with `PATH` omitted from the fixture directory, show four `Would create` blocks. Confirm that `--help` lists the flag. A normal run creates the four files with the proposed contents. |
| Existing `.devcontainer/devcontainer.json` and `mise.toml`, with missing Dev Container siblings | Run with `yes` for one group and `no` for the other, then reverse the answers in a fresh copy. Verify the two prompts, `Would replace` for approved existing files, `Would create` for approved missing siblings, and `Skipped` with full contents for every declined-group proposal. Compare each outcome with normal generation for the same answers. |
| Both existing groups declined | Exit with status `0`, show four `Skipped` blocks with full proposed contents, and leave the fixture unchanged. |
| Incompatible root and nested Python ranges of equal priority | Check that the menu shows both candidates and source paths. Choose a candidate and check that the CLI acknowledges it and prints a `mise.toml` block that matches what the corresponding normal run writes. |
| Same version conflict with an existing group and no interactive terminal | The original verification expected a `latest` warning and `Approval unavailable`. The [current version decision policy](tool-version-rules.md#use-the-same-registry-through-scaffold-generation) reports usable choices and exits with status `2` before the preview. |
| A regular file at `.devcontainer` | Report that path, exit with status `2`, and omit the completed preview. |
| Inject a destination metadata or template read failure | Exit with status `2`, report the affected path or template on stderr, and omit the completed preview. |
| Large-scan confirmation accepted | Finish the inventory and print the completed read-only preview. |
| Large-scan confirmation declined | Exit with status `1` and omit the completed preview. |
| Large-scan confirmation interrupted or input unavailable | Exit with status `2`, use the existing diagnostic, and omit the completed preview. |
| Version or replacement prompt interrupted | Exit with status `2`, use the existing diagnostic, and omit the completed preview. |

Run `uv run --locked python -m unittest discover -s tests` and `uv run --locked repotainer --help` from the checkout under test. In a terminal from the same checkout, run `uv run --locked repotainer --dry-run <fixture>` against a disposable project with existing configuration and conflicting Python declarations. Select a version, decline one replacement, approve the other, and inspect the report and unchanged fixture. Run `ruff check .`, `ruff format --check .`, `ty check`, Markdown lint, local link checks, and `git diff --check`. These checks exercise host-side generation and preview. The fixtures need no project virtual environment or container. [Development checks](../development.md#checks)

## Implementation verification

Verified the working tree based on `3c70093` on Linux on 2026-12-01.

| Check | Result |
| --- | --- |
| Shared selection checkpoint | The existing suite ran 86 tests. 85 passed and the Windows-only junction test skipped. |
| CLI acceptance and regression suite | The final suite ran 90 tests. 89 passed and the same junction test skipped. Coverage includes file-by-file parity, payload whitespace, explicit and default paths, version choices, independent approvals, unattended runs, blocked destinations, template read failure, scan confirmation outcomes, and interrupted prompts. An approved dry run leaves the tree unchanged and never calls the writer. |
| Checkout help and terminal smoke test | `--help` listed `--dry-run`. A pseudoterminal run with stdout redirected selected Python `3.12`, declined the Dev Container group, and approved Mise. Dry run left the temporary project unchanged. A normal run with the same answers replaced only `mise.toml`, byte for byte as previewed. |
| Repository checks | Ruff lint and formatting, ty, changed-document Markdown lint and local links, and `git diff --check` passed. Repository-wide Markdown lint reported five existing links to the deleted `version-format-research.md` in the tool version resolution design. |

*Drafted with EGM*
