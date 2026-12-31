# Repotainer CLI wizard

- Author: Suchi Pragya
- Status: Author-approved design. All ten EGM review findings resolved in the design.
- Implementation: Implemented and [verified locally](#implementation-verification).
- Date: 2026-12-05

## Overview

Repotainer should use Rich to present a compact scan summary followed by evidence grouped by tool. When a decision is required, the CLI should bring one question into focus, explain the available choices and their consequences, and record the answer before the next step opens. The final report should show what happened to each affected scaffold path.

## The Problem

Repotainer prints detection results as a Python object representation. Developers have to read through that output to locate the file and declaration behind a version choice. The replacement prompts then mix paths, full proposed contents, and a short yes-or-no question. In a mixed Dev Container group, the action label `Create` can appear beside a missing file that will only be created if the entire group is approved. Scrolling through successive prompts makes it harder to see what is currently being decided and which answers have already been recorded. [Current CLI contract](repository-inspection.md#invariants-and-side-effects) · [Replacement policy](tool-version-resolution.md#review-and-approve-writes-after-scanning)

## Goals

- Show the scan root, run mode, root Git directory status, and inventory counts in a compact summary. Keep all detected evidence and declaration read diagnostics available in the report, with evidence grouped by tool.
- Give each required interactive decision a prominent question and a flat layout. Show the relevant declarations or affected paths, the available choices, and what each answer will do. Make complete proposed file contents available before replacement approval.
- Collapse the finished question to a short record of the answer before opening the next one. Preserve the distinction between a recorded approval and a successful write.
- Keep piped output readable and append-only. Preserve interactive decisions when stdin and stderr are terminals and stdout is redirected. Preserve the existing dry-run proposal bytes and delimiters. [Dry-run report contract](cli-dry-run.md#report-each-outcome)

## Non-Goals

- Changes to the scan boundary, evidence rules, version resolution, approval defaults or group order, or scaffold write and rollback behavior.
- Structured exports, diffs, new CLI flags, and a migration to Inputflow.

## Technical Plan

### Command and terminal responsibilities

Keep [the Typer entry point](../../src/repotainer/cli.py) and its arguments. The [command handler](../../src/repotainer/commands/main.py) still owns workflow order, terminal eligibility, and exit handling. The scanner, detector, version resolver, scaffold planner, and writer still produce the facts and make the same decisions they make today. Put Rich rendering in a dedicated CLI presentation module. Pass it existing domain results and the choices available at each prompt. Input returns a selected value to the command. Only the command advances the workflow or calls the writer. Declare Rich directly when Repotainer imports it.

```text
Inspect root and report context → Scan (confirm large inventory if required)
    → Detect and report counts and evidence → Resolve and report recommendations
    → Inspect destinations and report existing configuration
    → Choose unresolved versions → Choose AI agents → Plan scaffold → Approve Dev Container → Approve Mise
    → Write and report results, or emit the dry-run report
```

### Reports and decisions

| Stage | Presentation |
| --- | --- |
| Root and inventory | After root validation, show the resolved root, run mode, and whether the root has a direct Git directory marker. Reuse the existing check, which excludes files, symlinks, and junctions. Show this context before scanning, including when the scan later aborts. Print retained file and directory counts and the pruned count only after detection succeeds. Invalid roots produce an error without a scan summary. |
| Evidence | On a terminal, show an evidence tree for each tool. Use branch guides for observations and distinct styles for file paths, field names, and literal values. On redirected stdout, keep the flat text report. Preserve detector tool, observation, and diagnostic order. Keep shared evidence in each applicable group and label presence-only observations. Print declaration diagnostics with the source path, reader and reason, including when there are no tool observations. Show an empty state when there is neither evidence nor a diagnostic. |
| Large inventory | Show the root, entry threshold, and the effect of continuing or stopping. Keep the existing input policy and default No. |
| Version conflict | Show the available requests with their source paths, declaration fields, and values. Keep the explicit `latest` option when prompting. Automatic requests remain messages and require no input. [Current unattended behavior](tool-version-rules.md#use-the-same-registry-through-scaffold-generation) |
| AI agents | Shown only when the repository has a sign of agent use. List every supported agent, with those named by their own files marked. Space changes a mark and Enter confirms. The typed fallback accepts numbers or `none`, and a blank answer keeps the marks. [Agent question](agent-selection.md#the-question) |
| Dev Container approval | Preview lists the exact affected paths and distinguishes replaced files from files created if approved. The typed fallback also lists the paths inline. Explain that declining keeps existing files and leaves missing files absent. |
| Mise approval | Make clear that approval replaces the entire file. The typed fallback also shows the current tool table when it can be read, ignoring a leading byte order mark. |
| Completion | Use the writer's result for actual created and replaced paths. Use the existing plan, replacement groups, and selection helper to identify withheld paths, including absent siblings. Label each withheld path Skipped or Approval unavailable from the recorded decision and prompt eligibility. Preserve recovery diagnostics. In dry run, keep the existing four-file plan order, action labels, framing, raw payload bytes, and completion line. |

Only the current question is active. Interactive pickers use a flat question and a short list of action labels. A hex palette separates headings, evidence, and outcomes, with text labels preserved under `NO_COLOR`. Terminals with limited color support receive the closest supported colors. When stdout is attached, show a compact opening and defer the detailed evidence report until the decisions finish. Redirected stdout keeps the full report in its original order. Replacement pickers keep exact file paths and contents in Preview. The typed fallback lists paths inline. A valid answer replaces that question with a short outcome line before the next question opens. Invalid input keeps the same question active and explains which inputs are accepted. Default No applies independently to each replacement group. The acknowledgement records the decision, and the completion report records the actual result. Offer a visible Preview option beside Yes and No at both replacement prompts. Preview shows the complete proposed contents for that group on stderr, using the same plan that would be applied after approval. Return to the same approval after previewing, with No still the default. The current question remains unanswered when Preview closes. Preview writes no files and does not advance the workflow. Write Preview as ordinary stderr output in plan order. Show a filename and a muted action label for each interactive file, then use Rich syntax highlighting with line numbers for Dockerfile, Bash, JSON, and TOML. Long lines wrap in the terminal. Use the same styled file renderer for Preview and the final interactive report. Keep the explicit delimiters and raw bytes when final dry-run output is redirected. Escape tabs and unsafe controls in interactive Preview and identify a missing final newline. The final dry-run payload bytes remain verbatim. [Current decision and write policy](tool-version-resolution.md#review-and-approve-writes-after-scanning)

### Streams and failure handling

Stdout carries the scan facts, grouped detection evidence and diagnostics, and the final report. Generation and dry run build the same per-file report from the plan and approval results. The flag skips the writer, reports proposed outcomes and includes proposed contents. Generation reports actual write outcomes. Stderr carries questions, decision acknowledgements, request recommendations, warnings, and errors. Route the complete prompt to stderr, including the input marker that Typer can currently emit on stdout. Keep version and replacement prompts available with redirected stdout when stdin and stderr are terminals. Keep the raw dry-run payload on the existing binary output path. Render repository-derived paths, declarations, configuration keys, diagnostics, warnings, and exceptions as literal text. Display control and bidirectional formatting characters as escapes. Wrapping changes terminal layout only. The final dry-run payload bytes and framing remain verbatim. [Dry-run stream and exit contract](cli-dry-run.md#report-each-outcome)

### Report size

Emit each tool group in order without accumulating a second full report buffer. Complete evidence can exceed the terminal scrollback limit. Redirect stdout to capture it in full while leaving stderr and stdin attached for decisions.

### Inputs and exits

Large-scan confirmation can read scripted stdin and is independent of the post-scan terminal requirement. At large-scan and replacement confirmations, trim whitespace and accept case-insensitive `y`/`yes` and `n`/`no`. Blank input is No. In either replacement group, `p` or `preview` opens Preview. Press `q` or Ctrl+C at any interactive question, including after Preview, to cancel before writing. With typed fallback, submit `q` with Enter. Version choices accept the existing numbered input and retain `latest` as an explicit option. On terminals that support redraw, version and replacement decisions show a focus marker and accept Up and Down to move, and Enter to submit the focused option. Replacement focus starts on No and resets to No after Preview. Typed shortcuts still work with Enter. If the picker cannot fit, the command displays the typed choices.

A large-scan decline exits with status `1`. EOF or Ctrl+C at that question exits with status `2` and the scan-confirmation error. EOF or Ctrl+C during version or replacement input exits with status `2` and the scaffold-selection cancellation error. Both interruption paths omit the completed report. A replacement decline or unavailable approval withholds that group and allows completion. Version choices and replacement approvals still require terminal stdin and stderr. An unattended conflict with usable version choices exits with status `2` before scaffold destination inspection. [Current version decision policy](tool-version-rules.md#use-the-same-registry-through-scaffold-generation)

### Active prompt redraw

Use append-only output by default. Enable redraw only on POSIX when stdin and stderr refer to the same foreground terminal, the terminal supports cursor movement and line erasure, and the renderer can own a complete visible prompt. Use a single stderr console with no background refresh, alternate screen, or global stream redirection. Render at the measured terminal width and prevent automatic wrapping at the rightmost column. Draw from column one and terminate each rendered row with a newline, leaving the cursor at column one immediately below the region. Require the rendered rows plus the input row to fit in the viewport.

Save terminal attributes and keep signals enabled. Disable terminal echo, including newline echo. For every decision picker, disable canonical input while reading keys and show the typed shortcut inline. Redraw the same bounded prompt when focus moves. After reading, clear exactly the rendered rows by moving up one row and erasing that row for each row owned by the renderer. Clear before printing a decision acknowledgement, validation feedback, or Preview. Restore terminal attributes in a finally block, including on EOF, Ctrl+C, or render failure. If cursor visibility is changed, restore it on the same paths.

Use append-only output for scripted input, different terminal devices, unsupported or dumb terminals, oversized prompts, or uncertain cursor ownership. Invalidate the region on a terminal resize, even if the dimensions return to their previous values. Leave the old region in scrollback and use ordinary output for the rest of that decision. Keep reports, previews, acknowledgement lines, warnings, and errors outside the redraw region. Verify that long invalid input, narrow wrapping, retries, short viewports, resize, and interruption preserve earlier output in a pseudoterminal.

## Alternatives Considered

| Alternative | Trade-off and disposition |
| --- | --- |
| Redraw the entire screen between decisions | A dedicated screen gives the current question more room, but requires its own scrolling for long evidence and careful screen restoration. Active-prompt redraw keeps earlier reports and decisions in ordinary scrollback. |
| Print all proposed contents before every replacement question | This exposes the full proposal immediately, but a long template can push the affected paths and the choice out of view. A visible Preview option returns to the same approval screen. |
| Rely on plain headings and labels for the interactive flow | Plain output works well for redirected streams and limited terminals. Rich gives the current question and recorded answers distinct visual treatment. |
| Use nested indentation or dense tables as the main layout | Indentation reduces the width available for paths and declarations. Dense tables need a second layout at narrow widths. The wizard uses a flat layout with one active question. |
| Extend Inputflow for this iteration | Adopting Inputflow now would require stream selection for redirected reports and a renderer for persistent output. Rich covers the report rendering for this iteration. |

## Detailed Implementation Plan

1. **Declare and lock Rich.** Modify [pyproject.toml](../../pyproject.toml) to add `rich>=15.0.0`. Refresh [uv.lock](../../uv.lock) without unrelated upgrades and regenerate [requirements.txt](../../requirements.txt) with `uv export --frozen --output-file=requirements.txt`. The export can correct the existing annotated-doc drift to the locked version. Preserve the Typer entry point, public arguments and options, and their help text.
2. **Create `src/repotainer/terminal.py`.** Bind one renderer per command invocation to injected stdin, stdout and stderr streams. Keep terminal capability detection and line reading behind this boundary so tests can supply streams and eligibility. Return a numbered version index or an approval outcome to the command. Handle Preview inside the approval interaction using the selected group's existing plan entries. EOF and Ctrl+C propagate to the command for phase-specific diagnostics and exit codes.
3. **Implement the prompt lifecycle in `src/repotainer/terminal.py`.** Implement the input rules and active-region redraw contract above. Use a POSIX-only terminal adapter with cleanup for echo and cursor state. Use the append-only renderer whenever the redraw checks fail.
4. **Modify [src/repotainer/commands/main.py](../../src/repotainer/commands/main.py).** Keep terminal eligibility and workflow order in the command. Bind invocation streams when running the command and use the renderer for reports and prompts. Keep the scanner callback and phase-specific exception handling. Remove dry-run-only stdout redirection once all prompt markers go to stderr. Preserve Preview outside the redraw region and the binary write path for the final dry-run report, flushing text before binary output. Use existing group and selection helpers for withheld paths and actual writer results for writes.
5. **Modify [tests/cli/](../../tests/cli/).** Move Typer prompt and command-module stream mocks to the invocation stream and input boundary. Reuse `_invoke_dry_run`, `_preview_files`, and `_assert_generation_matches_preview`. Replace detector-representation and ordering assertions with checks on the structured report, including pre-scan context and absence of counts on detection failure. Cover literal markup-like text and controls, independent approvals, repeated Preview, confirmation aliases, scripted and interrupted large scans, and unavailable post-scan prompts. Check fixture state and writer calls when Preview returns, before sending the approval answer.
6. **Update the user and design docs alongside implementation.** Revise [README.md](../../README.md) to explain the scan report, typed choices, Preview, and capturing full evidence on redirected stdout. Update [Repository inspection](repository-inspection.md) with the current workflow and streams, [CLI evidence output](cli-evidence-output.md) with the replacement for the temporary representation, [Tool version resolution](tool-version-resolution.md) with version and approval interactions, and [CLI dry run](cli-dry-run.md) with the shared Preview action and its stderr placement. Update this design and [the design index](SITEMAP.md) with the actual delivery state and verification evidence. Preserve historical verification entries as records of their original revisions.

The numbered plan defines the write boundary of one created file and twelve modified files. The Typer entry point and development guide are references.

### Checkpoints and verification

- **Dependencies** · Verify the lock with `uv lock --check`, inspect the export, and run the CLI help smoke check.
- **CLI integration** · Run the repository unit suite, Python lint and format checks, and type checks. Complete the terminal and byte-parity checks below before finalizing user documentation.
- **Documentation** · Run Markdown lint and resolve the links in the affected designs and index. Record actual implementation checks in the design.
- Run the [repository checks](../development.md#checks) for behavior, Python lint and formatting, types, the dependency lock, and Markdown. Inspect local links and review any formatter, hook, or export edits.
- Exercise the installed command in a pseudoterminal at around 40 and 80 columns. Verify that only the active prompt clears, earlier output stays in scrollback, Preview can exceed the viewport, and resizing or interrupting during input leaves the cursor and terminal usable. Include a short viewport, wrapped prompt rows, long invalid input, repeated attempts, and an append-only terminal.
- Repeat a mixed approval with stdout redirected and stdin and stderr attached to a terminal. Check that complete prompts, previews, and acknowledgements appear on stderr, and that stdout has no terminal control codes or prompt fragments. Compare every Would create and Would replace payload with files written from an equivalent fixture and identical answers, including paths that need no approval. Check withheld paths separately.
- Exercise a fresh project, conflicting declarations, no evidence, a large scan decline, an unattended run, and a scaffold failure. Check the existing exit statuses and use dry-run invocations to confirm that early exits omit the completed dry-run report. Verify readable output without color and usable append-only prompts on terminals without redraw support.

## Implementation verification

Verified on 2026-12-05 in the implementation working tree based on `62ec674`. The unit suite ran 92 tests, with 91 passing and one Windows junction test skipped. Ruff lint and formatting, ty, the dependency lock check, and Markdown lint passed.

Ran the installed entry point in a Linux pseudoterminal with a controlling terminal for stdin and stderr. Verified interactive redraw and Preview with stdout attached and redirected, at 80 and 40 columns. PTY tests moved focus with Up and Down and selected a Python version, Preview, and Yes with Enter. A four-row viewport and a resize during input used append-only output. A long invalid answer could be retried, and both `q` and Ctrl+C restored echo and exited with status `2`. PTY checks with and without `NO_COLOR` confirmed that the interactive accent is emitted only when color is enabled. Redirected stdout contained no prompt text or terminal control sequences. A matching interactive dry run and generation with redirected stdout declined Dev Container and approved Mise. The generated `mise.toml` matched the dry-run payload byte for byte, and the withheld files stayed unchanged or absent.

*Drafted with EGM*
