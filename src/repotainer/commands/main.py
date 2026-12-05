import sys
from pathlib import Path
from typing import Annotated

import typer

from repotainer.detection import BUILTIN_RULES, detect
from repotainer.scaffold import (
    ScaffoldConflictError,
    ScaffoldDestinations,
    ScaffoldPlan,
    ScaffoldWriteError,
    ToolRequests,
    existing_mise_tools,
    inspect_scaffold,
    plan_scaffold,
    select_scaffold_files,
    write_scaffold,
)
from repotainer.scanning.inventory import scan_inventory
from repotainer.scanning.repository import inspect_repository
from repotainer.terminal import (
    APPROVED,
    PRIMARY,
    SKIPPED,
    Terminal,
    WizardQuitError,
    display_path,
    display_text,
    source,
)
from repotainer.version_resolution import SUPPORTED_TOOLS, VersionResolution, resolve_tool

_MISE = Path("mise.toml")


def run(
    path: Annotated[Path, typer.Argument(help="Directory to inventory and scaffold.")] = Path("."),
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Preview scaffold decisions and contents without writing.")
    ] = False,
) -> None:
    """Inventory a directory, print detected tool evidence, and generate a dev container scaffold."""
    terminal = Terminal(sys.stdin, sys.stdout, sys.stderr)
    try:
        context = inspect_repository(path)
        mode = "Dry run" if dry_run else "Generate"
        git = "Found a .git directory" if context.has_git_directory else "No .git directory found"
        compact_report = terminal.compact and terminal.report.is_terminal
        if compact_report:
            terminal.line(f"Repotainer · {mode.lower()}", style=PRIMARY)
        else:
            terminal.line(f"Scan root: {display_path(context.scan_root)}", style=PRIMARY)
            terminal.line(f"{mode} · {git}")

        def confirm_scan(root: Path, threshold: int) -> bool:
            try:
                approved = (
                    terminal.confirm(f"Inventory at {display_path(root)} exceeds {threshold:,} entries. Continue?")
                    == "yes"
                )
            except (EOFError, KeyboardInterrupt) as exc:
                raise typer.Abort from exc
            if approved:
                terminal.line("Approved · Continue inventory", err=True, style=APPROVED)
            return approved

        inventory = scan_inventory(context.scan_root, confirm_scan)
    except (WizardQuitError, KeyboardInterrupt) as exc:
        terminal.line("Wizard cancelled. No files written.", err=True)
        raise typer.Exit(code=2) from exc
    except typer.Abort as exc:
        terminal.line("Error: Scan confirmation interrupted or input unavailable.", err=True)
        raise typer.Exit(code=2) from exc
    except (OSError, ValueError) as exc:
        terminal.line(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc

    if inventory is None:
        terminal.line("Inventory cancelled.", err=True)
        raise typer.Exit(code=1)

    result = detect(inventory, BUILTIN_RULES)
    files = sum(entry.kind == "file" for entry in inventory.entries)

    def report_evidence() -> None:
        if compact_report:
            terminal.line(f"Scan root: {display_path(context.scan_root)}")
            terminal.line(git)
        terminal.line(
            f"Files: {files} · Directories: {len(inventory.entries) - files} · Pruned directories: {inventory.pruned_directories}"
        )
        terminal.evidence(result)

    if compact_report:
        terminal.line(f"Scanned {files} files")
    else:
        report_evidence()

    resolutions = tuple(resolve_tool(tool) for tool in result.tools if tool.tool in SUPPORTED_TOOLS and tool.evidence)
    _report_recommendations(terminal, resolutions)
    try:
        destinations = inspect_scaffold(inventory.scan_root)
        if not terminal.compact:
            _report_existing(terminal, destinations)
        interactive = _can_prompt()
        try:
            requests = _choose_requests(terminal, resolutions, interactive=interactive)
            plan = plan_scaffold(destinations, requests)
            replace_devcontainer, replace_mise = _approve_replacements(terminal, plan, interactive=interactive)
        except WizardQuitError as exc:
            terminal.line("Wizard cancelled. No files written.", err=True)
            raise typer.Exit(code=2) from exc
        except (typer.Abort, EOFError, KeyboardInterrupt) as exc:
            if compact_report:
                report_evidence()
            terminal.line("Error: Scaffold selection cancelled.", err=True)
            raise typer.Exit(code=2) from exc
        if compact_report:
            terminal.line("")
            report_evidence()
        writes = (
            None
            if dry_run
            else write_scaffold(plan, replace_devcontainer=replace_devcontainer, replace_mise=replace_mise)
        )
    except ScaffoldConflictError as exc:
        if compact_report:
            report_evidence()
        terminal.line("Error: Scaffold conflicts. No files created.", err=True)
        for conflict in exc.paths:
            terminal.line(f"  {display_path(conflict)}", err=True)
        if exc.preserves_root_mise:
            terminal.line("Preserved existing mise.toml.", err=True)
        raise typer.Exit(code=2) from exc
    except ScaffoldWriteError as exc:
        reason = exc.cause.strerror or str(exc.cause)
        terminal.line(
            f"Error: Scaffold generation failed at {display_text(str(exc.path))}: {display_text(reason)}", err=True
        )
        if exc.rolled_back:
            terminal.line("  Rolled back scaffold writes from this run.", err=True)
        for path in exc.restored:
            terminal.line(f"  Restored: {display_path(path)}", err=True)
        for leftover, problem in exc.cleanup_problems:
            terminal.line(f"  Cleanup: {display_path(leftover)}: {display_text(problem)}", err=True)
        if exc.backup is not None:
            terminal.line(f"  Backup retained at {display_path(exc.backup)}", err=True)
        raise typer.Exit(code=2) from exc
    except ValueError as exc:
        terminal.line(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc

    selected = _selected_paths(plan, replace_devcontainer, replace_mise)
    withheld = "Skipped" if interactive else "Approval unavailable"
    if writes is None:
        outcomes = {path: "Would replace" if path in destinations.existing else "Would create" for path in selected}
    else:
        outcomes = dict.fromkeys(writes.created, "Created") | dict.fromkeys(writes.replaced, "Replaced")
    terminal.scaffold_report(
        tuple((path, outcomes.get(path, withheld), content) for path, content in plan.contents),
        dry_run=dry_run,
    )
    if writes is not None and writes.leftover_backup is not None:
        terminal.line(f"Warning: Could not remove backup at {display_path(writes.leftover_backup)}", err=True)


def _report_recommendations(terminal: Terminal, resolutions: tuple[VersionResolution, ...]) -> None:
    for resolution in resolutions:
        for diagnostic in resolution.diagnostics:
            terminal.line(f"Warning: {resolution.tool}: {diagnostic.message}", err=True)
            for item in diagnostic.evidence:
                terminal.line(f"  {source(item)}", err=True)
            for item in diagnostic.ignored:
                terminal.line(f"  Set aside: {source(item)}", err=True)
        if resolution.request is None:
            if not terminal.compact:
                terminal.line(f"Conflicting {resolution.tool} version declarations:", err=True)
                for item in resolution.conflict:
                    terminal.line(f"  {source(item)}", err=True)
        elif not terminal.compact:
            terminal.line(f'Recommended Mise request: {resolution.tool} = "{resolution.request}"', err=True)


def _report_existing(terminal: Terminal, destinations: ScaffoldDestinations) -> None:
    if not destinations.existing:
        return
    terminal.line("Existing scaffold files:", err=True)
    for path in sorted(destinations.existing):
        terminal.line(f"  {display_path(path)}", err=True)
    if _MISE in destinations.existing:
        for detail in _mise_details(destinations):
            terminal.line(detail, err=True)


def _mise_details(destinations: ScaffoldDestinations) -> tuple[str, ...]:
    tools = existing_mise_tools(destinations)
    if tools is None:
        return ("Could not read the existing Mise tool table.",)
    return tuple(
        f"Current Mise request: {tool!r} = " + (f'"{request}"' if request is not None else "custom request")
        for tool, request in tools
    )


def _can_prompt() -> bool:
    return sys.stdin.isatty() and sys.stderr.isatty()


def _choose_requests(
    terminal: Terminal, resolutions: tuple[VersionResolution, ...], *, interactive: bool
) -> ToolRequests:
    requests = []
    for resolution in resolutions:
        request = resolution.request
        if request is None:
            if interactive and resolution.choices:
                choices = tuple(
                    (str(number), f"{number}. {choice.request}", tuple(source(item) for item in choice.evidence))
                    for number, choice in enumerate(resolution.choices, 1)
                ) + ((str(len(resolution.choices) + 1), f"{len(resolution.choices) + 1}. latest", ()),)
                details = tuple(
                    line
                    for _, label, sources in choices
                    for line in (f"  {label}", *(f"     {item}" for item in sources))
                )
                options = tuple(choice.request for choice in resolution.choices) + ("latest",)
                while True:
                    answer = terminal.ask(
                        f"Choose a {'Python' if terminal.compact and resolution.tool == 'python' else resolution.tool} version",
                        details,
                        "Enter a choice number:",
                        choices=choices,
                    )
                    try:
                        choice_number = int(answer)
                    except ValueError:
                        choice_number = 0
                    if 1 <= choice_number <= len(options):
                        request = options[choice_number - 1]
                        break
                    terminal.line(f"Choose a number from 1 to {len(options)}.", err=True)
                terminal.line(f'Selected Mise request: {resolution.tool} = "{request}"', err=True, style=APPROVED)
            else:
                reason = "no usable candidate" if not resolution.choices else "unattended run"
                terminal.line(f'Warning: {resolution.tool}: using "latest" ({reason}).', err=True)
                request = "latest"
        requests.append((resolution.tool, request))
    return tuple(requests)


def _approve_replacements(terminal: Terminal, plan: ScaffoldPlan, *, interactive: bool) -> tuple[bool, bool]:
    existing = plan.destinations.existing
    approvals = []
    for label, is_mise in (("Dev Container scaffold", False), ("Mise configuration", True)):
        group, requires_approval = plan.replacement_group(is_mise=is_mise)
        if not interactive or not requires_approval:
            approvals.append(False)
            continue
        actions = tuple("Replace entire file" if path in existing else "Create if approved" for path, _ in group)
        details = [f"{action} · {display_path(path)}" for (path, _), action in zip(group, actions, strict=True)]
        if is_mise:
            details.extend(_mise_details(plan.destinations))
        details.append("Yes applies every listed change. No keeps existing files and leaves missing files absent.")
        details.append("Preview shows the complete proposed files.")
        while True:
            summary = (
                "Preview lists each file and change." if not is_mise else "Yes replaces the entire mise.toml file."
            )
            answer = terminal.confirm(f"Replace existing {label}?", tuple(details), preview=True, summary=summary)
            if answer != "preview":
                break
            for (path, content), action in zip(group, actions, strict=True):
                terminal.preview(path, action, content)
        approvals.append(answer == "yes")
        outcome = "Approved" if answer == "yes" else "Skipped"
        terminal.line(f"{outcome} · {label}", err=True, style=APPROVED if answer == "yes" else SKIPPED)
    return approvals[0], approvals[1]


def _selected_paths(plan: ScaffoldPlan, replace_devcontainer: bool, replace_mise: bool) -> set[Path]:
    return {
        path
        for path, _ in select_scaffold_files(plan, replace_devcontainer=replace_devcontainer, replace_mise=replace_mise)
    }
