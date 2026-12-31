"""Drive the installed CLI through a pseudoterminal, the way a person uses its menus."""

import os
import signal
import struct
import subprocess
import sys
import time
import tomllib
import unittest
from contextlib import suppress
from select import select

from tests.support import CliTestCase

try:
    import fcntl
    import pty
    import termios
except ImportError:
    raise unittest.SkipTest("pseudoterminals are unavailable") from None

UP, DOWN, ENTER, CTRL_D = b"\x1b[A", b"\x1b[B", b"\r", b"\x04"
MENU = "Move"
TIMEOUT = 20
# The child needs the pseudoterminal as its controlling terminal before the menus take key presses.
CHILD = """
import fcntl, sys, termios
fcntl.ioctl(0, termios.TIOCSCTTY, 0)
from repotainer.cli import main
main()
"""


class Session:
    def __init__(self, *args: str, columns: int = 80) -> None:
        self.master, self.slave = pty.openpty()
        self.resize(columns)
        self.before = termios.tcgetattr(self.slave)
        self.output = ""
        self.process = subprocess.Popen(
            [sys.executable, "-c", CHILD, *args],
            stdin=self.slave,
            stdout=self.slave,
            stderr=self.slave,
            start_new_session=True,
            env={**os.environ, "TERM": "xterm-256color", "NO_COLOR": "1"},
        )

    def resize(self, columns: int) -> None:
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", 40, columns, 0, 0))

    def _read(self) -> None:
        if select([self.master], [], [], 0.05)[0]:
            self.output += os.read(self.master, 65536).decode(errors="replace")

    def wait_for(self, text: str) -> None:
        """Wait for text that appeared since the last key press."""
        deadline = time.monotonic() + TIMEOUT
        while text not in self.output:
            if time.monotonic() > deadline or self.process.poll() is not None:
                self._read()
                if text in self.output:
                    return
                raise AssertionError(f"{text!r} not shown in:\n{self.output}")
            self._read()

    def press(self, keys: bytes, *, then: str = "") -> None:
        self.output = ""
        os.write(self.master, keys)
        if then:
            self.wait_for(then)

    def finish(self) -> int:
        deadline = time.monotonic() + TIMEOUT
        while self.process.poll() is None:
            if time.monotonic() > deadline:
                raise AssertionError(f"still running after:\n{self.output}")
            self._read()
        while select([self.master], [], [], 0)[0]:
            self._read()
        return self.process.returncode

    def close(self) -> None:
        if self.process.poll() is None:
            with suppress(ProcessLookupError):
                os.killpg(self.process.pid, signal.SIGKILL)
        self.process.wait()
        os.close(self.master)
        os.close(self.slave)


class TerminalTests(CliTestCase):
    def start(self, *args: str, columns: int = 80) -> Session:
        session = Session(*args, str(self.root), columns=columns)
        self.addCleanup(session.close)
        return session

    def tools(self) -> dict[str, str]:
        return tomllib.loads((self.root / "mise.toml").read_text(encoding="utf-8"))["tools"]

    def test_arrow_keys_choose_a_version(self) -> None:
        self.write_manifest_conflict(self.root)
        session = self.start()
        session.wait_for(MENU)
        self.assertIn("› 1. 3.12", session.output)
        session.press(UP, then="› 3. latest")
        session.press(DOWN, then="› 1. 3.12")
        session.press(DOWN, then="› 2. 3.13")
        session.press(ENTER)
        self.assertEqual(session.finish(), 0, session.output)
        self.assertEqual(self.tools(), {"python": "3.13"})
        self.assertIn("Scaffold result", session.output)
        self.assertEqual(termios.tcgetattr(session.slave), session.before)

    def test_typed_number_can_be_corrected(self) -> None:
        self.write_manifest_conflict(self.root)
        session = self.start()
        session.wait_for(MENU)
        session.press(b"9", then="Shortcut: 9")
        session.press(b"\x7f", then=MENU)
        session.press(b"3", then="Shortcut: 3")
        session.press(ENTER)
        self.assertEqual(session.finish(), 0, session.output)
        self.assertEqual(self.tools(), {"python": "latest"})

    def test_leaving_the_menu_writes_nothing(self) -> None:
        self.write_manifest_conflict(self.root)
        before = self._project_tree(self.root)
        for key, message in ((b"q", "Wizard cancelled"), (CTRL_D, "Scaffold selection cancelled")):
            with self.subTest(message=message):
                session = self.start()
                session.wait_for(MENU)
                session.press(key)
                self.assertEqual(session.finish(), 2, session.output)
                self.assertIn(message, session.output)
                self.assertEqual(self._project_tree(self.root), before)
                self.assertEqual(termios.tcgetattr(session.slave), session.before)

    def test_replacement_menu_keeps_files_unless_yes_is_chosen(self) -> None:
        self.write(".python-version", "3.13\n")
        original = '[tools]\npython = "3.12"\n'
        for keys, expected in (((), "3.12"), ((DOWN,), "3.13")):
            with self.subTest(expected=expected):
                self.write("mise.toml", original)
                session = self.start()
                session.wait_for(MENU)
                self.assertIn("› Keep existing files", session.output)
                for key in keys:
                    session.press(key, then="› Apply proposed changes")
                session.press(ENTER)
                self.assertEqual(session.finish(), 0, session.output)
                self.assertEqual(self.tools(), {"python": expected})
                for path in (self.root / ".devcontainer").iterdir():
                    path.unlink()

    def test_preview_shows_the_file_and_returns_to_the_menu(self) -> None:
        self.write(".python-version", "3.13\n")
        self.write("mise.toml", "[tools]\n")
        session = self.start("--dry-run")
        session.wait_for(MENU)
        session.press(UP, then="› Preview files")
        # Wait for text that the menu on screen before the key press cannot contain.
        session.press(ENTER, then='python = "3.13"')
        session.wait_for("› Keep existing files")
        session.press(ENTER)
        self.assertEqual(session.finish(), 0, session.output)
        self.assertIn("Dry run complete. No files written.", session.output)
        self.assertEqual((self.root / "mise.toml").read_text(), "[tools]\n")

    def test_narrow_terminal_asks_for_a_number_instead(self) -> None:
        self.write_manifest_conflict(self.root)
        session = self.start(columns=25)
        session.wait_for("q to quit")
        self.assertNotIn("›", session.output)
        session.press(b"1\n")
        self.assertEqual(session.finish(), 0, session.output)
        self.assertEqual(self.tools(), {"python": "3.12"})

    def test_space_marks_agents_and_enter_confirms(self) -> None:
        self.write("CLAUDE.md")
        for columns in (80, 40):
            with self.subTest(columns=columns):
                session = self.start(columns=columns)
                session.wait_for("q Quit")
                self.assertIn("› [ ] Antigravity CLI", session.output)
                self.assertIn("  [x] Claude Code", session.output)
                session.press(b" ", then="› [x] Antigravity CLI")
                session.press(DOWN, then="› [x] Claude Code")
                # Other keys do nothing here, unlike the shortcuts in the other menus.
                session.press(b"3 ", then="› [ ] Claude Code")
                session.press(ENTER)
                self.assertEqual(session.finish(), 0, session.output)
                self.assertIn("Selected AI agents: Antigravity CLI", session.output)
                self.assertEqual(self.tools(), {"antigravity-cli": "latest"})
                self.assertEqual(termios.tcgetattr(session.slave), session.before)
                (self.root / "mise.toml").unlink()
                for path in (self.root / ".devcontainer").iterdir():
                    path.unlink()

    def test_agent_question_can_be_typed_or_left(self) -> None:
        self.write("CLAUDE.md")
        session = self.start()
        session.wait_for("q Quit")
        session.press(b"q")
        self.assertEqual(session.finish(), 2, session.output)
        self.assertFalse((self.root / "mise.toml").exists())
        session = self.start(columns=25)
        session.wait_for("q to quit")
        self.assertIn("[x] 2. Claude Code", session.output)
        session.press(b"3\n")
        self.assertEqual(session.finish(), 0, session.output)
        self.assertEqual(self.tools(), {"codex": "latest"})
