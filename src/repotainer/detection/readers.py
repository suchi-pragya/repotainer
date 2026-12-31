import codecs
import json
import re
import stat
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, time
from functools import cached_property
from pathlib import Path
from types import MappingProxyType
from xml.etree import ElementTree

from repotainer.detection.model import Diagnostic, JsonValue, TomlValue, is_path_component
from repotainer.scanning.inventory import InventoryEntry

FILE_SIZE_LIMIT = 1024 * 1024
START_SIZE = 1024
_STRING_OR_COMMENT = re.compile(r'("(?:[^"\\]|\\.)*+")|//[^\n]*|/\*(?s:.*?)\*/')


@dataclass(frozen=True, slots=True)
class _Failure:
    reason: str


class MatchedEntryReader:
    """Read content on demand and share the outcome for one inventory entry."""

    def __init__(self, root: Path, entry: InventoryEntry) -> None:
        self._root = root
        self._entry = entry
        self.diagnostics: list[Diagnostic] = []

    def read_text(self, entry: InventoryEntry) -> str | None:
        self._check_entry(entry)
        return self._text

    def read_start(self, entry: InventoryEntry) -> str | None:
        """Return up to the first 1 KiB, whatever the size of the file."""
        self._check_entry(entry)
        return self._start

    def read_toml(self, entry: InventoryEntry) -> Mapping[str, TomlValue] | None:
        self._check_entry(entry)
        return self._toml

    def read_json(self, entry: InventoryEntry) -> Mapping[str, JsonValue] | None:
        self._check_entry(entry)
        return self._json

    def read_jsonc(self, entry: InventoryEntry) -> Mapping[str, JsonValue] | None:
        """Return a JSON object from a file that can contain `//` and `/* */` comments."""
        self._check_entry(entry)
        return self._jsonc

    def read_xml(self, entry: InventoryEntry) -> ElementTree.Element | None:
        """Return the root element, which every rule for this entry shares and must not change."""
        self._check_entry(entry)
        return self._xml

    def _check_entry(self, entry: InventoryEntry) -> None:
        if entry != self._entry or entry.kind != "file":
            raise ValueError("readers require the matched regular-file entry")

    @cached_property
    def _text(self) -> str | None:
        content = self._decoded
        if isinstance(content, _Failure):
            self._diagnose("text", content)
            return None
        return content

    @cached_property
    def _start(self) -> str | None:
        content = self._read_bytes(START_SIZE)
        if not isinstance(content, _Failure):
            try:
                # The cut can fall inside a character, which the incremental decoder leaves out.
                return codecs.getincrementaldecoder("utf-8")().decode(content)
            except UnicodeDecodeError:
                content = _Failure("invalid-utf8")
        self._diagnose("text", content)
        return None

    @cached_property
    def _toml(self) -> Mapping[str, TomlValue] | None:
        content = self._decoded
        if isinstance(content, _Failure):
            self._diagnose("toml", content)
            return None
        try:
            # Python's parser rejects a leading byte order mark, which uv accepts.
            parsed = tomllib.loads(content.removeprefix("\ufeff"))
            return MappingProxyType({key: _freeze_toml(value) for key, value in parsed.items()})
        except ValueError, RecursionError:
            self._diagnose("toml", _Failure("invalid-toml"))
            return None

    @cached_property
    def _json(self) -> Mapping[str, JsonValue] | None:
        return self._parse_json()

    @cached_property
    def _jsonc(self) -> Mapping[str, JsonValue] | None:
        return self._parse_json(comments=True)

    def _parse_json(self, *, comments: bool = False) -> Mapping[str, JsonValue] | None:
        content = self._decoded
        if isinstance(content, _Failure):
            self._diagnose("json", content)
            return None
        if comments:
            # Keep strings, which can contain comment markers.
            content = _STRING_OR_COMMENT.sub(lambda match: match[1] or " ", content)
        try:
            # npm also ignores a leading byte order mark.
            parsed = json.loads(content.removeprefix("\ufeff"), parse_constant=_reject_constant)
            if not isinstance(parsed, dict):
                self._diagnose("json", _Failure("expected-object"))
                return None
            return MappingProxyType({key: _freeze_json(value) for key, value in parsed.items()})
        except ValueError, RecursionError:
            self._diagnose("json", _Failure("invalid-json"))
            return None

    @cached_property
    def _xml(self) -> ElementTree.Element | None:
        # The parser gets bytes because an XML file names its own encoding.
        content = self._content
        if isinstance(content, _Failure):
            self._diagnose("xml", content)
            return None
        try:
            # Entity declarations can expand a small file into a huge one, and build files do not need them.
            if b"<!ENTITY" not in content:
                return ElementTree.fromstring(content)
        except ElementTree.ParseError, LookupError, ValueError, RecursionError:
            pass
        self._diagnose("xml", _Failure("invalid-xml"))
        return None

    def _diagnose(self, reader: str, failure: _Failure) -> None:
        self.diagnostics.append(Diagnostic(self._entry.relative_path, reader, failure.reason))

    @cached_property
    def _content(self) -> bytes | _Failure:
        content = self._read_bytes(FILE_SIZE_LIMIT + 1)
        if not isinstance(content, _Failure) and len(content) > FILE_SIZE_LIMIT:
            return _Failure("too-large")
        return content

    @cached_property
    def _decoded(self) -> str | _Failure:
        content = self._content
        if isinstance(content, _Failure):
            return content
        try:
            return content.decode("utf-8")
        except UnicodeDecodeError:
            return _Failure("invalid-utf8")

    def _read_bytes(self, limit: int) -> bytes | _Failure:
        try:
            path = self._checked_path()
            if isinstance(path, _Failure):
                return path
            with path.open("rb") as stream:
                content = stream.read(limit)
        except FileNotFoundError:
            return _Failure("missing")
        except OSError:
            return _Failure("read-error")
        return content

    def _checked_path(self) -> Path | _Failure:
        parts = self._entry.relative_path
        if not parts or not all(map(is_path_component, parts)):
            return _Failure("rejected-path")

        path = self._root
        for position, part in enumerate(parts, start=1):
            path /= part
            metadata = path.lstat()
            if getattr(metadata, "st_reparse_tag", 0) == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", -1):
                return _Failure("rejected-path")
            is_expected_type = stat.S_ISREG if position == len(parts) else stat.S_ISDIR
            if not is_expected_type(metadata.st_mode):
                return _Failure("rejected-path")

        if not path.resolve(strict=True).is_relative_to(self._root):
            return _Failure("rejected-path")
        return path


def _freeze_toml(value: object) -> TomlValue:
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze_toml(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(map(_freeze_toml, value))
    if isinstance(value, (str, int, float, date, time)):
        return value
    raise TypeError("unexpected TOML value")


def _reject_constant(name: str) -> None:
    # Python accepts NaN and the infinities, which are not JSON.
    raise ValueError(f"invalid JSON constant: {name}")


def _freeze_json(value: object) -> JsonValue:
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze_json(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(map(_freeze_json, value))
    if value is None or isinstance(value, (str, int, float)):
        return value
    raise TypeError("unexpected JSON value")
