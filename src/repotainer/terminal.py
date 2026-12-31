"""Rich reports and inline decisions on the invocation streams."""

import os
import signal
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from select import select
from threading import current_thread, main_thread
from typing import Literal, TextIO

import typer
from rich.console import Console
from rich.padding import Padding
from rich.syntax import Syntax
from rich.text import Text
from rich.tree import Tree

from repotainer.detection.model import DetectionResult, Evidence

try:
    import termios
except ImportError:
    termios = None

type Choice = tuple[str, str, tuple[str, ...]]
type Confirmation = Literal["yes", "no", "preview"]

PRIMARY = "bold #81D8D0"
APPROVED = "bold #A7DEA5"
SKIPPED = "bold #E8C187"
_TOOL_STYLE = "bold #BDAAF5"
_PATH_STYLE = "#CBD5E3"
_FIELD_STYLE = "#A8B6C9"
_VALUE_STYLE = "#F4D19B"
_GUIDE_STYLE = "#66788A"

_ACTION_STYLES = {
    "Created": APPROVED,
    "Would create": APPROVED,
    "Replaced": "bold #A8C9FD",
    "Would replace": "bold #A8C9FD",
    "Skipped": f"dim {_FIELD_STYLE}",
    "Approval unavailable": SKIPPED,
}

_PREVIEW_LEXERS = {"Dockerfile": "docker", "setup.sh": "bash", "devcontainer.json": "json", "mise.toml": "toml"}


class WizardQuitError(Exception):
    """The user asked to leave the wizard before approving the plan."""


def display_text(value: str) -> str:
    return value if value.isprintable() else repr(value)[1:-1]


def display_path(path: Path) -> str:
    return display_text(path.as_posix())


def source(evidence: Evidence) -> str:
    path = display_path(Path(*evidence.path))
    field = f" {'.'.join(evidence.field)!r}" if evidence.field else ""
    if evidence.value is None:
        return f"{path}{field} (present)"
    return f"{path}{field} = {evidence.value!r}"


class Terminal:
    def __init__(self, stdin: TextIO, stdout: TextIO, stderr: TextIO) -> None:
        self.stdin = stdin
        self.stdout = stdout
        self.stderr = stderr
        self.report = Console(file=stdout, highlight=False)
        self.error = Console(file=stderr, highlight=False)
        self._redraw_invalidated = False

    def line(self, value: str, *, err: bool = False, style: str = "") -> None:
        console = self.error if err else self.report
        console.print(Text(display_text(value), style), soft_wrap=not console.is_terminal)

    @property
    def compact(self) -> bool:
        return self.stdin.isatty() and self.error.is_terminal and not self.error.is_dumb_terminal

    def evidence(self, result: DetectionResult) -> None:
        if self.report.is_terminal:
            self.report.print()
        self.line("Detected evidence", style=PRIMARY)
        if not result.tools and not result.diagnostics:
            self.line("No tool evidence found.")
        for tool in result.tools:
            if self.report.is_terminal and not self.report.is_dumb_terminal:
                group = Tree(Text(display_text(tool.tool), _TOOL_STYLE), guide_style=_GUIDE_STYLE)
                for observation in tool.evidence:
                    label = Text(display_path(Path(*observation.path)), _PATH_STYLE)
                    if observation.field:
                        label.append("\n" + display_text(".".join(observation.field)), _FIELD_STYLE)
                    if observation.value is not None:
                        label.append("  →  " if observation.field else "\n→  ", _GUIDE_STYLE)
                        label.append(repr(observation.value), _VALUE_STYLE)
                    else:
                        label.append("  ·  present", f"dim {_FIELD_STYLE}")
                    group.add(label)
                self.report.print(group)
            else:
                self.line(tool.tool)
                for observation in tool.evidence:
                    self.line(f"  {source(observation)}")
        for diagnostic in result.diagnostics:
            path = display_path(Path(*diagnostic.path))
            self.line(f"  {path} ({diagnostic.reader}): {diagnostic.reason}")

    def scaffold_report(self, entries: tuple[tuple[Path, str, bytes], ...], *, dry_run: bool) -> None:
        styled = self.report.is_terminal and not self.report.is_dumb_terminal
        if styled:
            self.report.print()
            self.line("Proposed scaffold" if dry_run else "Scaffold result", style=PRIMARY)
        if dry_run:
            self.stdout.flush()
            for path, outcome, content in entries:
                if styled:
                    self._styled_file(self.report, path, outcome, content)
                else:
                    header = f"{outcome} {display_path(path)}\n--- Begin proposed contents ---\n".encode()
                    typer.echo(header + content + b"\n--- End proposed contents ---", file=self.stdout)
            if styled:
                self.report.print()
            self.line("Dry run complete. No files written.", style="bold" if styled else "")
            return

        if styled:
            for path, outcome, _ in entries:
                self._styled_file(self.report, path, outcome)
        else:
            for label in ("Created", "Replaced"):
                paths = tuple(path for path, outcome, _ in entries if outcome == label)
                if paths:
                    self.line(f"{label} scaffold files:")
                    for path in paths:
                        self.line(f"  {display_path(path)}")
        if not any(outcome in ("Created", "Replaced") for _, outcome, _ in entries):
            self.line("No scaffold files changed.")
        if not styled:
            for path, outcome, _ in entries:
                if outcome not in ("Created", "Replaced"):
                    self.line(f"{outcome} {display_path(path)}")

    @staticmethod
    def _safe_code(content: bytes) -> str:
        return "".join(char if char == "\n" or char.isprintable() else repr(char)[1:-1] for char in content.decode())

    def _styled_file(self, console: Console, path: Path, action: str, content: bytes | None = None) -> None:
        if content is not None:
            console.print()
        console.print(
            Text.assemble(
                (display_path(path), f"bold {_PATH_STYLE}"),
                ("  ·  ", _GUIDE_STYLE),
                (display_text(action), _ACTION_STYLES.get(action, _FIELD_STYLE)),
            )
        )
        if content is None:
            return
        console.print(
            Padding(
                Syntax(
                    self._safe_code(content),
                    _PREVIEW_LEXERS.get(path.name, "text"),
                    theme="monokai",
                    background_color="default",
                    line_numbers=True,
                    word_wrap=True,
                ),
                (0, 0, 0, 1),
            )
        )
        if not content.endswith(b"\n"):
            console.print(Text("No final newline", "dim"))

    def preview(self, path: Path, action: str, content: bytes) -> None:
        if self.error.is_terminal and not self.error.is_dumb_terminal:
            self._styled_file(self.error, path, action, content)
            return
        self.line(f"{action} {display_path(path)}", err=True)
        self.line("--- Begin proposed contents ---", err=True)
        self.stderr.write(self._safe_code(content))
        if not content.endswith(b"\n"):
            self.stderr.write("\n[No final newline]\n")
        self.line("--- End proposed contents ---", err=True)

    def confirm(
        self, question: str, details: tuple[str, ...] = (), *, preview: bool = False, summary: str = ""
    ) -> Confirmation:
        options = "[y/N/p]" if preview else "[y/N]"
        choices = (
            (("no", "Keep existing files", ()), ("yes", "Apply proposed changes", ()), ("preview", "Preview files", ()))
            if preview
            else (("no", "Stop scan", ()), ("yes", "Continue scan", ()))
        )
        while True:
            answer = self.ask(question, details, options, choices=choices, summary=summary).lower()
            if answer in ("y", "yes"):
                return "yes"
            if answer in ("", "n", "no"):
                return "no"
            if preview and answer in ("p", "preview"):
                return "preview"
            self.line("Choose Yes, No, or Preview." if preview else "Choose Yes or No.", err=True)

    def choose_many(self, question: str, labels: tuple[str, ...], marked: set[int], *, summary: str = "") -> set[int]:
        """Return the indexes of the chosen labels, starting from the marked ones."""
        marked = set(marked)
        choices = tuple((str(number), label, ()) for number, label in enumerate(labels, 1))
        while True:
            answer = self.ask(
                question,
                (summary,) if summary else (),
                "Enter the numbers to include, or none. Leave blank to keep the marked ones",
                choices=choices,
                summary=summary,
                marked=marked,
            ).lower()
            if not answer:
                return marked
            if answer == "none":
                return set()
            numbers = answer.replace(",", " ").split()
            if numbers and all(number in {value for value, _, _ in choices} for number in numbers):
                return {int(number) - 1 for number in numbers}
            self.line(f"Enter numbers from 1 to {len(labels)}, or none.", err=True)

    def ask(
        self,
        question: str,
        details: tuple[str, ...],
        options: str,
        *,
        choices: tuple[Choice, ...] = (),
        summary: str = "",
        marked: set[int] | None = None,
    ) -> str:
        """Return the answer. With `marked`, Space updates the marks and an empty answer accepts them."""
        with self._redraw_region(keys=bool(choices)) as region:
            if region is not None:
                fd, size, resized = region
                focus = 0
                typed = ""
                while True:
                    # A spare column avoids pending autowrap, and a spare row holds the cursor.
                    with self.error.capture() as capture:
                        if choices:
                            self._picker(
                                question,
                                summary,
                                choices,
                                focus,
                                typed,
                                max(1, size.columns - 1),
                                marked,
                            )
                        else:
                            self._question(
                                question,
                                details,
                                options + "  ·  Enter to submit (input hidden)",
                                width=max(1, size.columns - 1),
                            )
                    rendered = capture.get()
                    rows = rendered.count("\n")
                    if not (size.columns >= (30 if choices else 2) and 0 < rows < size.lines) or resized():
                        break
                    self.stderr.write("\r" + rendered.replace("\n", "\r\n"))
                    self.stderr.flush()
                    try:
                        if not choices:
                            return self._readline()
                        answer, focus, typed, redraw = self._pick_input(
                            fd,
                            focus,
                            typed,
                            len(choices),
                            lambda: not resized() and self._same_size(fd, size),
                            marked,
                        )
                    finally:
                        if not resized() and self._same_size(fd, size):
                            self.stderr.write("\r" + "\x1b[1A\x1b[2K" * rows)
                        else:
                            self._redraw_invalidated = True
                            self.stderr.write("\r\n")
                        self.stderr.flush()
                    if not redraw:
                        if not answer and not typed and marked is None:
                            return choices[focus][0]
                        return answer
        if marked is not None:
            details = (
                *details,
                *(
                    f"  [{'x' if index in marked else ' '}] {index + 1}. {label}"
                    for index, (_, label, _) in enumerate(choices)
                ),
            )
        self._question(question, details, options + " · q to quit")
        return self._readline()

    def _picker(
        self,
        question: str,
        summary: str,
        choices: tuple[Choice, ...],
        focus: int,
        typed: str,
        width: int,
        marked: set[int] | None,
    ) -> None:
        self.error.print(width=width)
        self.error.print(Text(display_text(question), "bold"), width=width)
        if summary:
            self.error.print(Text(display_text(summary), "dim"), width=width)
        for index, (_, label, _) in enumerate(choices):
            marker = "› " if index == focus else "  "
            if marked is not None:
                marker += "[x] " if index in marked else "[ ] "
            self.error.print(Text(marker + display_text(label), PRIMARY if index == focus else ""), width=width)
        if marked is not None:
            footer = "↑/↓ Move · Space Select · Enter Confirm · q Quit"
        else:
            footer = f"Shortcut: {display_text(typed[-10:])}" if typed else "↑/↓ Move · Enter Select · q Quit"
        self.error.print(Text(footer, "dim"), width=width)

    @staticmethod
    def _pick_input(
        fd: int, focus: int, typed: str, count: int, can_redraw: Callable[[], bool], marked: set[int] | None
    ) -> tuple[str, int, str, bool]:
        while True:
            key = os.read(fd, 1)
            if key in (b"", b"\x04"):
                raise EOFError
            if key in (b"q", b"Q"):
                raise WizardQuitError
            if key in (b"\r", b"\n"):
                return typed.strip(), focus, typed, False
            if key == b"\x1b":
                sequence = b""
                for _ in range(2):
                    if not select([fd], [], [], 0.05)[0]:
                        break
                    sequence += os.read(fd, 1)
                if sequence in (b"[A", b"OA", b"[B", b"OB"):
                    focus = (focus + (-1 if sequence.endswith(b"A") else 1)) % count
                    typed = ""
                else:
                    continue
            elif marked is not None:
                if key != b" ":
                    continue
                marked ^= {focus}
            elif key in (b"\x7f", b"\b"):
                typed = typed[:-1]
            elif b" " <= key <= b"~" and len(typed) <= 256:
                typed += key.decode("ascii") if len(typed) < 256 else "!"
                if len(typed) > 12:
                    continue
            else:
                continue
            if can_redraw():
                return "", focus, typed, True

    def _question(self, question: str, details: tuple[str, ...], options: str, *, width: int | None = None) -> None:
        self.error.print(Text(display_text(question), PRIMARY), width=width)
        for detail in details:
            self.error.print(
                Text(display_text(detail)), width=width, soft_wrap=width is None and not self.error.is_terminal
            )
        self.error.print(Text(options, "bold"), width=width)

    def _readline(self) -> str:
        line = self.stdin.readline()
        if not line:
            raise EOFError
        answer = line.strip()
        if answer.lower() == "q":
            raise WizardQuitError
        return answer

    @staticmethod
    def _same_size(fd: int, size: os.terminal_size) -> bool:
        try:
            return os.get_terminal_size(fd) == size
        except OSError:
            return False

    @contextmanager
    def _redraw_region(self, *, keys: bool) -> Generator[tuple[int, os.terminal_size, Callable[[], bool]] | None]:
        if (
            termios is None
            or self._redraw_invalidated
            or current_thread() is not main_thread()
            or not os.environ.get("TERM")
            or self.error.is_dumb_terminal
        ):
            yield None
            return
        try:
            fd = self.stdin.fileno()
            output = self.stderr.fileno()
            if (
                not self.stdin.isatty()
                or not self.stderr.isatty()
                or os.ttyname(fd) != os.ttyname(output)
                or os.tcgetpgrp(fd) != os.getpgrp()
            ):
                yield_region = False
            else:
                attrs = termios.tcgetattr(fd)
                size = os.get_terminal_size(output)
                yield_region = bool(attrs[3] & termios.ICANON and attrs[3] & termios.ISIG)
        except OSError, ValueError, termios.error:
            yield_region = False
        if not yield_region:
            yield None
            return

        changed = False

        def resize(*_: object) -> None:
            nonlocal changed
            changed = True

        previous = signal.signal(signal.SIGWINCH, resize)
        try:
            quiet = attrs[:]
            quiet[3] &= ~(termios.ECHO | termios.ECHONL)
            if keys:
                quiet[3] &= ~termios.ICANON
                quiet[6] = attrs[6][:]
                quiet[6][termios.VMIN] = 1
                quiet[6][termios.VTIME] = 0
            try:
                termios.tcsetattr(fd, termios.TCSANOW, quiet)
            except termios.error:
                yield None
                return
            try:
                yield fd, size, lambda: changed
            finally:
                termios.tcsetattr(fd, termios.TCSANOW, attrs)
        finally:
            signal.signal(signal.SIGWINCH, previous)
