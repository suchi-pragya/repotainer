"""Java versions that a Gradle build script states as plain values, read without running the script.

A script is a program, so this reads only assignments in a few known blocks. Conditions, loops, functions, and
unknown blocks are skipped.
"""

import re
from collections.abc import Iterator

from repotainer.detection.model import EntryReader, Evidence
from repotainer.scanning.inventory import InventoryEntry

TOOLCHAIN = "java.toolchain.languageVersion"
KOTLIN_TOOLCHAIN = "kotlin.jvmToolchain"
SOURCE_LEVEL = "sourceCompatibility"
TARGET_LEVEL = "targetCompatibility"
RELEASE = "options.release"

_COMPILE = "compile"
_ANDROID = "android"
_VARIABLE = "variable"
_FIELDS = {
    TOOLCHAIN: TOOLCHAIN,
    KOTLIN_TOOLCHAIN: KOTLIN_TOOLCHAIN,
    f"{KOTLIN_TOOLCHAIN}.languageVersion": KOTLIN_TOOLCHAIN,
    f"{_COMPILE}.{RELEASE}": RELEASE,
    **{
        f"{prefix}{level}": level
        for level in (SOURCE_LEVEL, TARGET_LEVEL)
        for prefix in ("", "java.", f"{_COMPILE}.", f"{_ANDROID}.compileOptions.")
    },
}

# Comments and strings come first, so that braces and slashes inside them do not count.
_TOKEN = re.compile(
    r"""
    (?P<comment>//[^\n]*|/\*.*?(?:\*/|\Z))
    |(?P<string>\"{3}.*?(?:\"{3}|\Z)|'{3}.*?(?:'{3}|\Z)|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'
        |(?<=[=(,~])[ \t]*/(?![/*])(?:\\.|[^/\\\n])+/)
    |(?P<mark>[{}();\n])
    |[^/"'{}();\n=(,~]+|.
    """,
    re.DOTALL | re.VERBOSE,
)
_PREFIX = re.compile(r"(?:(?:project|this|it|tasks)\s*\.\s*)+")
_NAME = r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*"
_ASSIGNMENT = re.compile(rf"({_NAME})\s*(?:=(?!=)\s*(.+)|\(\s*(.+?)\s*\)|[ \t]+(?![=(])(.+))", re.DOTALL)
_DEFINITION = re.compile(rf"(?:val|var|def|final|int|String)\s+({_NAME})(?:\s*:\s*\w+)?\s*=\s*(.+)", re.DOTALL)
_REPEATED_ASSIGNMENT = re.compile(rf"(?:{_NAME}\s*=(?!=)\s*)+")
_REFERENCE = re.compile(
    r"((?:JavaLanguageVersion\.of|JavaVersion\.toVersion)\(\s*)?(?:(?:project|rootProject|ext)\.)*([A-Za-z_]\w*)(\s*\))?"
)
LITERAL = re.compile(r"[0-9.]+|\"[^\"$]*\"|'[^']*'|JavaVersion\.VERSION_[0-9_]+")
_LEVEL = re.compile(
    r"(?:JavaLanguageVersion\.of\(\s*|JavaVersion\.toVersion\(\s*)?"
    r"(?:(?P<quote>[\"']?)(?P<level>(?:1\.)?[1-9][0-9]{0,8})(?P=quote)"
    r"|JavaVersion\.VERSION_(?P<constant>(?:1_)?[1-9][0-9]{0,8}))(?:\s*\))?"
)
_STATEMENT_LIMIT = 500

# Blocks that apply their content to projects, or once a plugin is present.
_TRANSPARENT = re.compile(
    r"allprojects|subprojects|afterEvaluate|tasks|(?:project|configure)\s*\([^{}]*\)"
    r"|(?:plugins|pluginManager)\.with(?:Id|Plugin|Type)\b[^{}]*"
)
_EXTENSION = re.compile(r"(?:extensions\.)?configure\s*[<(]\s*(Java|KotlinJvm)\w*Extension(?:::class|\.class)?\s*[>)]")
_ANDROID_EXTENSION = re.compile(
    r"(?:extensions\.)?configure\s*[<(]\s*(?:[a-z]+\.)*"
    r"(?:Base|Common|Application|BaseAppModule|Library|DynamicFeature|Test)Extension(?:::class|\.class)?\s*[>)]"
)
_COMPILE_TASKS = re.compile(
    r"compile\w*Java"
    r"|withType\s*[<(]\s*JavaCompile(?:::class|\.class)?\s*[>)]\s*(?:\(\s*\))?\s*(?:\.\s*(?:configureEach|all))?"
    r"|named\s*(?:<\s*JavaCompile\s*>)?\s*\(\s*[\"']compile\w*Java[\"']\s*(?:,\s*JavaCompile(?:::class|\.class)?\s*)?\)"
    r"(?:\s*\.\s*configure)?"
)


def script_version(entry: InventoryEntry, reader: EntryReader, field: str) -> Evidence | None:
    """Extract one kind of declaration. A script that repeats it for several tasks gives its highest number."""
    if not entry.relative_path[-1].endswith((".gradle", ".gradle.kts")):
        return None
    text = reader.read_text(entry)
    if text is None or field.rpartition(".")[2] not in text:
        return None
    variables: dict[str, list[str]] = {}
    values = []
    for name, value in _assignments(text):
        if name.startswith(_VARIABLE):
            variables.setdefault(name.rpartition(".")[2], []).append(value)
        elif _FIELDS.get(name) == field:
            values.append(value)
    if not values:
        return None
    value = max((_resolve(value, variables, text) for value in values), key=lambda item: script_level(item) or 0)
    return Evidence(entry.relative_path, tuple(field.split(".")), value)


def script_level(value: str) -> int | None:
    """Return the Java release that a plain value names, reading the old `1.8` form as 8."""
    match = _LEVEL.fullmatch(value)
    return int(re.split(r"[._]", match["level"] or match["constant"])[-1]) if match else None


def _assignments(text: str) -> Iterator[tuple[str, str]]:
    """Yield the full name and the value of each assignment outside unknown blocks."""
    blocks: list[tuple[str | None, str, int]] = []
    block: str | None = ""
    statement = ""
    parentheses = 0
    for token in _TOKEN.finditer(text.removeprefix("\ufeff") + "\n"):
        mark = token["mark"]
        if token["comment"]:
            continue
        if mark == "{":
            blocks.append((block, statement, parentheses))
            block = _enter(block, statement.strip())
            statement, parentheses = "", 0
        elif mark in ("}", ";", "\n") and (mark != "\n" or parentheses == 0):
            # A line that ends in `=` continues on the next one.
            if mark == "\n" and statement.rstrip().endswith("="):
                continue
            if block is not None and (found := _assignment(block, statement.strip())):
                yield found
            statement = ""
            if mark == "}":
                if not blocks:
                    return
                block, statement, parentheses = blocks.pop()
                statement += "{}"
        else:
            parentheses += {"(": 1, ")": -1}.get(mark or "", 0)
            statement += token[0]


def _enter(block: str | None, header: str) -> str | None:
    """Return the name of a nested block, or None when its content is not read."""
    if block is None or len(header) > _STATEMENT_LIMIT:
        return None
    header = _PREFIX.sub("", header, count=1)
    if extension := _EXTENSION.fullmatch(header):
        name = "java" if extension[1] == "Java" else "kotlin"
    elif _ANDROID_EXTENSION.fullmatch(header):
        name = _ANDROID
    elif _COMPILE_TASKS.fullmatch(header):
        name = _COMPILE
    elif _TRANSPARENT.fullmatch(header):
        return block
    elif re.fullmatch(_NAME, header):
        name = header
    else:
        return None
    return f"{block}.{name}" if block else name


def _assignment(block: str, statement: str) -> tuple[str, str] | None:
    if len(statement) > _STATEMENT_LIMIT:
        return None
    if definition := _DEFINITION.fullmatch(statement):
        return f"{_VARIABLE}.{definition[1]}", definition[2]
    match = _ASSIGNMENT.fullmatch(_PREFIX.sub("", statement, count=1))
    if match is None:
        return None
    name = re.sub(r"^compile\w*Java\.", f"{_COMPILE}.", match[1].removesuffix(".set"))
    value = _REPEATED_ASSIGNMENT.sub("", match[2] or match[3] or match[4], count=1)
    name = f"{block}.{name}" if block else name
    if ".ext." in f".{name}":
        name = f"{_VARIABLE}.{name}"
    return name, " ".join(value.split())


def _resolve(value: str, variables: dict[str, list[str]], text: str) -> str:
    """Replace a variable that the same script sets once, to a plain value."""
    reference = _REFERENCE.fullmatch(value)
    found = variables.get(reference[2], []) if reference else []
    if reference is None or len(found) != 1 or not LITERAL.fullmatch(found[0]):
        return value
    # Count assignments in skipped blocks too, because one of them can change the value.
    if len(re.findall(rf"\b{reference[2]}\b\s*(?::\s*\w+\s*)?=(?!=)", text)) != 1:
        return value
    return f"{reference[1] or ''}{found[0]}{reference[3] or ''}"
