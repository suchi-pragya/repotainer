# Clearer output and prompts for Repotainer

- Author: Suchi Pragya
- Date: 2026-12-05
- Status: Working hypothesis for discussion. EGM Goldfish review pending.

## Overview

Repotainer should open with a compact scan summary and evidence grouped by tool. At an interactive decision, give the question its own screen with the evidence or affected paths, explicit choices, and the consequence of each answer. After submission, reduce the completed decision to one outcome line and open the next step. Use Rich for the first implementation and keep the terminal renderer separate from the code that makes and applies decisions.

## Analysis

### Interactive wizard

Use a flat layout with a prominent question, one accent color, and space between the context and options. The active screen shows just the current decision and short outcomes from earlier steps. Show the large-scan confirmation only when the current scan policy calls for it. After scanning, show the compact summary and tool evidence. Then show any unresolved version choice, followed by Dev Container approval and Mise approval when each is needed. Keep the user's explicit answers visible as outcome lines, such as `Python version selected / 3.13` or `Dev Container changes skipped`. Finish with the actual scaffold results or the dry-run report.

The Astro reference was exercised interactively in a temporary directory with `npm create astro@latest -- --dry-run --skip-houston`. Moving between options redrew the active choices. Submitting an answer left the chosen value visible before the next prompt opened. Repotainer's sample follows the same decision rhythm with its own layout and wording. [Astro installer](https://docs.astro.build/en/install-and-setup/)

The Rich prototype exercised three sample decisions in order. Python 3.13 was selected, Dev Container changes were declined, and replacing Mise was approved. The final screen showed three skipped Dev Container paths and `Would replace` for Mise. The prototype used typed choices, cleared the terminal between decisions, and showed shortened proposals. The author generally liked this direction. How to open full proposals from an approval screen and how much of the active terminal region to redraw are still open. Preserve access to the complete proposed content before approval and keep redirected output append-only.

### Where to put attention

- **Before scanning** show the resolved root once, the run mode, and whether a local `.git` directory was found. This gives context if the scan pauses for confirmation. Keep the scan counts on one line after detection succeeds. The Git line describes only the root check, including for worktrees that use a `.git` file.
- **After scanning** replace the detector representation with one compact evidence group per detected tool. Lead with declarations, their relative paths, fields when present, and literal values. Put presence-only observations on short continuation lines. Keep shared sources visible under every tool that observed them. Print declaration read diagnostics beside the evidence on stdout. Show a short empty state when there is no evidence.
- **By default** retain every observation and diagnostic. The earlier evidence design explicitly asked for full visibility for rule authors, and the current dry-run design keeps that evidence on stdout. A developer-facing summary with an optional detail flag could reduce noise on a large tree, but it would change that default and add a flag. First try the smaller change and see how the grouped list reads on a representative large scan. [CLI evidence output](docs/designs/cli-evidence-output.md#goals) · [Dry-run report](docs/designs/cli-dry-run.md#report-each-outcome)
- **Where decisions happen** show automatic Mise requests on stderr. Keep their actual source declarations visible in the evidence list. Use explicit source attribution for menu candidates and resolver diagnostics, which already carry source records. A resolved request does not always have a single governing declaration, and the resolver does not return general provenance for successful requests. Avoid inferring that a presence-only file pins `latest` or that one path alone explains a version computed from several constraints. [Resolver result](src/repotainer/version_resolution.py#L31)

### Version choices and replacement prompts

Use a numbered menu with one request per choice and one indented line per source. Include the field and declared value under each source. Multiple files can support one choice. Keep `latest` as its own numbered option and print the accepted request afterward. Preserve conflict sources and existing warnings, including ignored declarations and both fallback reasons. Some conflict evidence can lack a usable candidate, so the menu alone cannot replace the conflict diagnostic. Keep existing tool requests visible before overwrite approval.

Ask about the Dev Container group first and Mise second. Directly before each confirmation, show the exact paths, “Replace entire file” and “Create if approved” labels, and the current full pre-approval proposal on stderr. Follow the preview with a Yes/No consequence line and keep the default No. For Dev Container, say that No keeps existing files and leaves missing files uncreated. For Mise, emphasize that Yes replaces the whole file. A group with no existing file needs no approval. Cutting the pre-approval contents would save space, but it would remove the opportunity to inspect the exact change before saying Yes. [Approval design](docs/designs/tool-version-resolution.md#review-and-approve-writes-after-scanning)

### Final report

| Label | What the developer should learn |
| --- | --- |
| `Would create` | Dry run selected this absent path. |
| `Would replace` | Dry run selected this existing path after approval. |
| `Skipped` | The developer declined the group. A missing sibling shares this label. |
| `Approval unavailable` | The group needed approval and the post-scan prompt conditions were absent. A missing sibling shares this label. |
| `Error` | Stderr identifies the failed operation and path when available. Write failures keep their rollback, cleanup, and backup details. An early failure ends without a completed report. |

For dry run, print a short heading, then the existing per-file outcome, path and raw proposal block in plan order for all four destinations. Keep the existing completion line. For normal runs, report actual Created and Replaced paths and distinguish preserved groups by the reason their approval was withheld. Use one line per preserved group, with the missing-file consequence where relevant. Use actual write results for success reporting. An unavailable approval or an explicit decline still allows completion with exit 0. Keep exit 1 for declining a large scan and exit 2 for the existing handled error and cancellation paths. Scanner confirmation has its own input policy. [Current exit and stream behavior](docs/designs/repository-inspection.md#invariants-and-side-effects)

## Alternatives weighed

| Treatment | Benefit | Cost |
| --- | --- | --- |
| Plain headings and labels | Delivers the clearer wording on every output stream with existing emitters. | A busy terminal has fewer visual cues for sections and high-impact decisions. |
| Light Rich treatment | Bold headings and restrained styling on outcomes, selection and errors make the same single-column output easier to scan. | Requires stream-aware rendering and literal text handling. Rich is already resolved through Typer. If Repotainer starts importing it, declare it directly. |
| Structured Rich treatment | A tool table and a status/path table let the eye scan requests and outcomes across rows. A grouped prompt panel makes the approval boundary visible. | Long paths and conditions fight for column space. Box outlines consume room, and a second layout is needed at narrow widths. Bordered payloads would also invite accidental changes to the preview bytes. |

Use the flat evidence layout for the report and a dedicated Rich panel for the active decision. The earlier indented report and expanding approval sections were superseded by the wizard direction. The layouts below document the earlier report exploration. The wizard section above owns the current decision flow. [Rich console](https://rich.readthedocs.io/en/stable/console.html) · [Locked dependency export](requirements.txt#L24)

### Fresh project

Observed generation output, with the temporary root normalized and the detector representation shortened here. The recommendation lines are stderr. The rest is stdout.

```text
No .git directory found at /work/fresh. Continuing with inventory.
Scan root: /work/fresh
Files: 3
Directories: 0
Pruned directories: 0
DetectionResult(tools=(ToolEvidence(...), ...), diagnostics=())
Recommended Mise request: python = "3.13.7"
Recommended Mise request: uv = "latest"
Created scaffold files:
  .devcontainer/Dockerfile
  .devcontainer/setup.sh
  mise.toml
  .devcontainer/devcontainer.json
```

Light proposal, shown without styling. Mise requests stay on stderr.

```text
Generate scaffold in /work/fresh
Local .git directory absent
Scanned 3 files, 0 directories, 0 pruned

Detected evidence
  Python
    .python-version = "3.13.7"
    pyproject.toml · project.requires-python = ">=3.13,<3.14"
    uv.lock (presence)
  uv
    uv.lock (presence)

Mise requests
  Python  3.13.7
  uv      latest

Scaffold result
  Created  .devcontainer/Dockerfile
  Created  .devcontainer/setup.sh
  Created  mise.toml
  Created  .devcontainer/devcontainer.json
```

### Mixed-approval dry run

Observed excerpts from a temporary project. The developer chose Python 3.12, declined Dev Container, and approved Mise. The excerpt omits the repeated conflict sources, most proposal contents, and the opening scan output.

```text
stderr
  1. 3.12 from examples/legacy/pyproject.toml 'project.requires-python' = '>=3.12,<3.13'
  2. 3.13 from pyproject.toml 'project.requires-python' = '>=3.13,<3.14'
  3. latest
Choose a python version: 1
Selected Mise request: python = "3.12"
Proposed Dev Container scaffold changes:
  Create .devcontainer/Dockerfile:
  Create .devcontainer/setup.sh:
  Replace entire file .devcontainer/devcontainer.json:
Replace existing Dev Container scaffold? [y/N]: n
Proposed Mise configuration changes:
  Replace entire file mise.toml:
Replace existing Mise configuration? [y/N]: y

stdout (file headers only)
Skipped .devcontainer/Dockerfile
Skipped .devcontainer/setup.sh
Would replace mise.toml
Skipped .devcontainer/devcontainer.json
Dry run complete. No files written.
```

Light proposal. The approval excerpts omit the full pre-approval content between each path and the consequence line. The final report shows all four outcomes and one sample payload. Bracketed notes mark payloads omitted from this excerpt.

```text
stderr
Python version choices
  1. 3.12
     examples/legacy/pyproject.toml
       project.requires-python = ">=3.12,<3.13"
  2. 3.13
     pyproject.toml
       project.requires-python = ">=3.13,<3.14"
  3. latest
Choose a Python version: 1
Selected Mise request: python = "3.12"

Dev Container approval
  Create if approved  .devcontainer/Dockerfile
  Create if approved  .devcontainer/setup.sh
  Replace entire file .devcontainer/devcontainer.json
Yes applies all three changes.
No keeps the existing file and leaves missing files uncreated.
Approve these Dev Container changes? [y/N]: n

Mise approval
  Current Python request: "3.11"
  Replace entire file mise.toml
Yes replaces the entire file. No keeps the current file.
Approve replacing mise.toml? [y/N]: y

stdout (report excerpt)
Dry-run result
Skipped .devcontainer/Dockerfile
[full proposal omitted]
Skipped .devcontainer/setup.sh
[full proposal omitted]
Would replace mise.toml
--- Begin proposed contents ---
[tools]
python = "3.12"

--- End proposed contents ---
Skipped .devcontainer/devcontainer.json
[full proposal omitted]
Dry run complete. No files written.
```

A structured treatment could display this overview before the four raw blocks. It would bring the effect of both answers together, at the cost of repeating the paths and outcomes. The same layout could show four Created rows for a fresh generation.

```text
Outcome        Path                               Reason
Skipped        .devcontainer/Dockerfile           Group declined
Skipped        .devcontainer/setup.sh             Group declined
Would replace  mise.toml                          Approved
Skipped        .devcontainer/devcontainer.json    Group declined
```

### Narrow terminals, color and redirects

Use a single column as the default. At about 40 columns, put a path or declaration on an indented continuation line if it cannot fit beside its label. Wrap explanatory prose without clipping paths, values, choices or reasons. Keep dry-run proposal bytes on the existing binary output path with their existing delimiters. The terminal may visually wrap long payload lines. The CLI should preserve their bytes, including blank lines, indentation, trailing spaces, CRLF and a missing final newline.

Use meaningful text labels in every mode. With color disabled, show the same text with no color. If choosing a fully plain `NO_COLOR` mode, explicitly bypass styling because Rich can still emit bold or dim when color is disabled. Pass repository text as literal text with control characters escaped in display fields. Avoid interpreting paths as markup, automatic links or emoji. Plain redirected stdout should contain no styling codes or layout wraps. Style stderr independently, and preserve interaction with stdout redirected if stdin and stderr are terminals. Keep prompts, suggestions, existing-config details and warnings on stderr. Keep scan and detection facts, including declaration read diagnostics, and final reports on stdout. [Rich console behavior](https://rich.readthedocs.io/en/stable/console.html#terminal-detection) · [Rich text](https://rich.readthedocs.io/en/stable/text.html)

The documented stream split and current normal generation have a small discrepancy. In a pseudoterminal with redirected stdout, Typer sent the final ASCII space of the normal-run confirmation to stdout. It appeared before the success report. The dry-run wrapper already routes that fragment to stderr. Treat consistently routing the fragment to stderr as a presentation fix if the author wants the next iteration to align normal generation with the documented contract. Preserve the prompt decision and exit behavior in either case.

## Scope and staging

This proposal covers reports, prompt wording, and the interactive transition between decisions. Preserve version rules, menu numbering and validation, approval defaults and group order, terminal eligibility, exit codes, scan boundaries, generated files and exact dry-run payloads. Diffs, structured export, progress animations and new input flags are outside this iteration.

Once the wizard concept is reviewed and accepted, carry its wording and stream placement into the owning designs before implementation. Verify with the existing CLI fixtures and targeted terminal checks at narrow and wide widths, color disabled, and redirected stdout with interactive stderr. Cover fresh generation, all four approval combinations, unattended and interrupted input, declaration and destination errors, and byte-for-byte preview parity. Keep assertions for behavior and payloads. Replace assertions tied to the detector representation only after the new presentation is accepted.

Baseline at `62ec674` used disposable projects and the existing virtual environment. The unittest suite ran 90 tests with one skip. Fresh generation and mixed-approval preview both exited 0. The before excerpts are observed output with editorial omissions. The proposed layouts are sketches.
