import sys
from dataclasses import replace
from pathlib import Path
from typing import Annotated

import typer

from repotainer.agents import AGENTS, Agent, find_agent_signs
from repotainer.detection import BUILTIN_REGISTRY, ToolRegistry, detect
from repotainer.detection.model import LATEST, ToolEvidence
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
from repotainer.version_resolution import VersionChoice, VersionResolution, resolve_tool

_MISE = Path("mise.toml")


def run(
    path: Annotated[Path, typer.Argument(help="Directory to inventory and scaffold.")] = Path("."),
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Preview scaffold decisions and contents without writing.")
    ] = False,
) -> None:
    """Inventory a directory, print detected tool evidence, and generate a dev container scaffold."""
    _run(path, dry_run=dry_run, registry=BUILTIN_REGISTRY)


def _run(path: Path, *, dry_run: bool, registry: ToolRegistry) -> None:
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

    result = detect(inventory, registry.rules)
    agent_signs = find_agent_signs(inventory)
    result = replace(result, tools=tuple(sorted((*result.tools, *agent_signs), key=lambda tool: tool.tool)))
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

    resolutions = tuple(
        resolve_tool(tool, definition.installation)
        for tool in result.tools
        if tool.evidence and (definition := registry.get(tool.tool)) is not None and definition.installation is not None
    )
    interactive = _can_prompt()
    _report_recommendations(terminal, resolutions, interactive=interactive)
    if not interactive and any(resolution.choices for resolution in resolutions):
        if compact_report:
            report_evidence()
        terminal.line("Error: Version selection requires terminals on stdin and stderr.", err=True)
        raise typer.Exit(code=2)
    try:
        destinations = inspect_scaffold(inventory.scan_root)
        if not terminal.compact:
            _report_existing(terminal, destinations, registry)
        try:
            requests = _choose_requests(terminal, resolutions, registry=registry)
            agents = _choose_agents(terminal, agent_signs, requests, interactive=interactive)
            plan = plan_scaffold(destinations, requests, agents=agents, registry=registry)
            replace_devcontainer, replace_mise = _approve_replacements(
                terminal, plan, interactive=interactive, registry=registry
            )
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


def _report_recommendations(
    terminal: Terminal, resolutions: tuple[VersionResolution, ...], *, interactive: bool
) -> None:
    for resolution in resolutions:
        tool = display_text(resolution.tool)
        for diagnostic in resolution.diagnostics:
            terminal.line(f"Warning: {tool}: {diagnostic.message}", err=True)
            for item in diagnostic.evidence:
                terminal.line(f"  {source(item)}", err=True)
            for item in diagnostic.ignored:
                terminal.line(f"  Set aside: {source(item)}", err=True)
        if resolution.request is None:
            if not terminal.compact or not interactive:
                terminal.line(f"Conflicting {tool} version declarations:", err=True)
                for item in resolution.conflict:
                    terminal.line(f"  {source(item)}", err=True)
            if not interactive:
                for choice in resolution.choices:
                    terminal.line(f"  Candidate: {display_text(choice.request)}", err=True)
                    for item in choice.evidence:
                        terminal.line(f"    {source(item)}", err=True)
        elif not terminal.compact:
            terminal.line(f'Recommended Mise request: {tool} = "{display_text(resolution.request)}"', err=True)


def _report_existing(terminal: Terminal, destinations: ScaffoldDestinations, registry: ToolRegistry) -> None:
    if not destinations.existing:
        return
    terminal.line("Existing scaffold files:", err=True)
    for path in sorted(destinations.existing):
        terminal.line(f"  {display_path(path)}", err=True)
    if _MISE in destinations.existing:
        for detail in _mise_details(destinations, registry):
            terminal.line(detail, err=True)


def _mise_details(destinations: ScaffoldDestinations, registry: ToolRegistry) -> tuple[str, ...]:
    tools = existing_mise_tools(destinations, registry=registry)
    if tools is None:
        return ("Could not read the existing Mise tool table.",)
    return tuple(
        f"Current Mise request: {tool!r} = "
        + (f'"{display_text(request)}"' if request is not None else "custom request")
        for tool, request in tools
    )


def _can_prompt() -> bool:
    return sys.stdin.isatty() and sys.stderr.isatty()


def _choose_requests(
    terminal: Terminal, resolutions: tuple[VersionResolution, ...], *, registry: ToolRegistry
) -> ToolRequests:
    requests = []
    for resolution in resolutions:
        request = resolution.request
        if request is None:
            request = _prompt_for_request(terminal, resolution, registry)
        requests.append((resolution.tool, request))
    return tuple(requests)


def _prompt_for_request(terminal: Terminal, resolution: VersionResolution, registry: ToolRegistry) -> str:
    definition = registry.get(resolution.tool)
    assert definition is not None and resolution.choices
    latest = next((choice for choice in resolution.choices if choice.request == LATEST), VersionChoice(LATEST, ()))
    options = (*(choice for choice in resolution.choices if choice.request != LATEST), latest)
    choices = tuple(
        (str(number), f"{number}. {display_text(choice.request)}", tuple(map(source, choice.evidence)))
        for number, choice in enumerate(options, 1)
    )
    details = tuple(
        line for _, label, sources in choices for line in (f"  {label}", *(f"     {item}" for item in sources))
    )
    while True:
        answer = terminal.ask(
            f"Choose a {display_text(definition.label)} version", details, "Enter a choice number:", choices=choices
        )
        try:
            choice_number = int(answer)
        except ValueError:
            choice_number = 0
        if 1 <= choice_number <= len(options):
            request = options[choice_number - 1].request
            terminal.line(
                f'Selected Mise request: {display_text(resolution.tool)} = "{display_text(request)}"',
                err=True,
                style=APPROVED,
            )
            return request
        terminal.line(f"Choose a number from 1 to {len(options)}.", err=True)


def _choose_agents(
    terminal: Terminal, signs: tuple[ToolEvidence, ...], requests: ToolRequests, *, interactive: bool
) -> tuple[Agent, ...]:
    """Offer every agent once a sign is found. Without a terminal, keep the ones their own files point to."""
    if not signs:
        return ()
    found = {tool.tool for tool in signs}
    marked = {index for index, agent in enumerate(AGENTS) if agent.id in found}
    if interactive:
        has_node = any(tool == "node" for tool, _ in requests)
        marked = terminal.choose_many(
            "Which AI agents should the Dev Container include?",
            tuple(agent.label + (" (adds Node.js)" if agent.needs_node and not has_node else "") for agent in AGENTS),
            marked,
            summary="Found " + ", ".join(sorted("/".join(item.path) for tool in signs for item in tool.evidence)),
        )
    agents = tuple(agent for index, agent in enumerate(AGENTS) if index in marked)
    names = ", ".join(agent.label for agent in agents)
    if interactive:
        message = f"Selected AI agents: {names}" if agents else "No AI agents selected"
    elif agents:
        message = f"AI agents added from repository signs: {names}"
    else:
        message = "AI agent use found, but no specific agent. None added."
    terminal.line(message, err=True, style=APPROVED if agents else SKIPPED)
    return agents


def _approve_replacements(
    terminal: Terminal, plan: ScaffoldPlan, *, interactive: bool, registry: ToolRegistry
) -> tuple[bool, bool]:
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
            details.extend(_mise_details(plan.destinations, registry))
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
