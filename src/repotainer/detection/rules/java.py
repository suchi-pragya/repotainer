import re
from dataclasses import dataclass
from functools import partial

from repotainer.detection.model import (
    LATEST,
    EntryReader,
    Evidence,
    InstallationPolicy,
    ParseFailure,
    Selector,
    ToolDefinition,
    VersionOperations,
    VersionSource,
)
from repotainer.detection.rules.gradle_script import (
    KOTLIN_TOOLCHAIN,
    LITERAL,
    RELEASE,
    SOURCE_LEVEL,
    TARGET_LEVEL,
    TOOLCHAIN,
    script_level,
    script_version,
)
from repotainer.detection.rules.pom import POM, enforcer_rule, plugin_option, pom_property
from repotainer.detection.rules.properties import property_value
from repotainer.detection.rules.sdkmanrc import SDKMANRC, candidate
from repotainer.scanning.inventory import InventoryEntry

_NUMBER = r"(?:0|[1-9][0-9]{0,8})"
_VERSION = rf"[1-9][0-9]{{0,8}}(?:\.{_NUMBER}){{0,3}}"
_VENDOR = (
    r"(?:corretto|graalvm-community|liberica|microsoft|openjdk|oracle|oracle-graalvm"
    r"|sapmachine|semeru-openj9|temurin|zulu)"
)
_LEVEL = re.compile(r"(?:1\.)?[1-9][0-9]{0,8}")
_RANGE = re.compile(rf"({_VERSION})|\[({_VERSION})(?:,(?:{_VERSION})?[\])]|\])")
_KNOWN_RANGE = re.compile(r"[\[(][0-9., \-\[\]()]*[\])]|[0-9][0-9.]*-[0-9]+")
_PIN = re.compile(rf"(?:({_VENDOR})-)?({_VERSION}(?:\.{_NUMBER}){{0,2}})(?:_([0-9]{{1,8}}))?(?:\+[0-9A-Za-z._]+)?")
# Names from jEnv and other vendors, early-access builds, and the installed Java.
_KNOWN_PIN = re.compile(r"[a-z][a-z0-9-]*-[0-9][0-9A-Za-z.+_-]*|[0-9][0-9.]*-ea(?:\+[0-9]+)?|system")
_TEMURIN_ID = re.compile(rf"({_VERSION})(?:\+[0-9A-Za-z.]+)?-tem")
_KNOWN_ID = re.compile(r"[0-9][0-9A-Za-z.+_-]*-[a-z][a-z0-9]*")
_REQUEST = re.compile(rf"{_VERSION}|{_VENDOR}-{_VERSION}(?:\.{_NUMBER}){{0,2}}")

_OLDEST = (8,)
# Temurin, the default in Mise, began after these releases had ended.
_NEVER_IN_TEMURIN = frozenset({9, 10, 12, 13, 14, 15})
_COMPILER_OPTIONS = ("release", "source", "target", "testRelease", "testSource", "testTarget")

type Version = tuple[int, ...]


@dataclass(frozen=True, slots=True)
class Constraint:
    """Releases from `minimum` up, limited to a `pin` version or line and to its `vendor` when there is one."""

    minimum: Version = ()
    pin: Version = ()
    vendor: str = ""


def _version_file(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    """Extract the first line that is not blank or a comment."""
    content = reader.read_text(entry)
    if content is None:
        return None
    lines = (line.partition("#")[0].strip() for line in content.removeprefix("\ufeff").splitlines())
    version = next(filter(None, lines), None)
    return Evidence(entry.relative_path, value=version) if version else None


def _daemon_file(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    version = property_value(entry, reader, "toolchainVersion")
    return Evidence(entry.relative_path, ("toolchainVersion",), version) if version else None


def _version(value: str) -> Version:
    """Convert a version to numbers, reading the old `1.8` form as 8."""
    version = tuple(map(int, value.split(".")))
    return version[1:] if version[0] == 1 and len(version) > 1 else version


def parse_level(value: str) -> Constraint | ParseFailure:
    """Parse a Java level for the compiler, such as `17` or `1.8`."""
    if _LEVEL.fullmatch(value):
        return Constraint(minimum=_version(value))
    # The property is defined in another file, on the command line, or by Maven.
    return ParseFailure.UNSUPPORTED if "${" in value else ParseFailure.INVALID


def parse_enforcer(value: str) -> Constraint | ParseFailure:
    """Parse the lower end of a Maven version range. A bare version is also a minimum."""
    compact = "".join(value.split())
    if match := _RANGE.fullmatch(compact):
        return Constraint(minimum=_version(match[1] or match[2]))
    return ParseFailure.UNSUPPORTED if "${" in value or _KNOWN_RANGE.fullmatch(compact) else ParseFailure.INVALID


def _pin(version: Version, vendor: str = "") -> Constraint | ParseFailure:
    return ParseFailure.UNSUPPORTED if version < _OLDEST else Constraint(pin=version, vendor=vendor)


def parse_script_level(value: str) -> Constraint | ParseFailure:
    """Parse a Java level written in a Gradle script, such as `'17'` or `JavaVersion.VERSION_1_8`."""
    if level := script_level(value):
        return Constraint(minimum=(level,))
    # Anything else is code, which only Gradle can evaluate.
    return ParseFailure.INVALID if LITERAL.fullmatch(value) else ParseFailure.UNSUPPORTED


def parse_toolchain(value: str) -> Constraint | ParseFailure:
    """Parse the one Java line that a Gradle toolchain accepts."""
    level = parse_script_level(value)
    return level if isinstance(level, ParseFailure) else _pin(level.minimum)


def parse_daemon(value: str) -> Constraint | ParseFailure:
    return _pin(_version(value)) if _LEVEL.fullmatch(value) else ParseFailure.INVALID


def parse_version_file(value: str) -> Constraint | ParseFailure:
    if match := _PIN.fullmatch(value):
        update = (int(match[3]),) if match[3] else ()
        return _pin(_version(match[2]) + update, match[1] or "")
    return ParseFailure.UNSUPPORTED if _KNOWN_PIN.fullmatch(value) else ParseFailure.INVALID


def parse_sdkman(value: str) -> Constraint | ParseFailure:
    """Parse a Temurin identifier. Other vendors number their builds differently in SDKMAN and Mise."""
    if match := _TEMURIN_ID.fullmatch(value):
        return _pin(_version(match[1]), "temurin")
    return ParseFailure.UNSUPPORTED if _KNOWN_ID.fullmatch(value) else ParseFailure.INVALID


def validate_request(value: str) -> bool:
    return value == LATEST or _REQUEST.fullmatch(value) is not None


def _intersect(constraints: tuple[Constraint, ...]) -> Constraint | None:
    minimum = max(item.minimum for item in constraints)
    pin = max((item.pin for item in constraints), key=len)
    vendors = {item.vendor for item in constraints if item.vendor}
    if len(vendors) > 1 or any(item.pin != pin[: len(item.pin)] for item in constraints):
        return None
    # A pinned line is assumed to reach a minimum inside it.
    if pin and minimum[: len(pin)] > pin:
        return None
    return Constraint(minimum, pin, next(iter(vendors), ""))


def _select(shared: Constraint, _: tuple[Constraint, ...]) -> str:
    version = shared.pin or max(shared.minimum, _OLDEST)
    vendor = shared.vendor or ("openjdk" if version[0] in _NEVER_IN_TEMURIN else "")
    return "-".join(filter(None, (vendor, ".".join(map(str, version)))))


_POM_SOURCES = (
    VersionSource("java-version-property", POM, partial(pom_property, name="java.version"), parse_level),
    *(
        VersionSource(f"property-{option}", POM, partial(pom_property, name=f"maven.compiler.{option}"), parse_level)
        for option in _COMPILER_OPTIONS
    ),
    *(
        VersionSource(
            f"plugin-{option}",
            POM,
            partial(plugin_option, plugin="maven-compiler-plugin", option=option),
            parse_level,
        )
        for option in _COMPILER_OPTIONS
    ),
    VersionSource("enforcer", POM, partial(enforcer_rule, rule="requireJavaVersion"), parse_enforcer),
)

_SCRIPT_SOURCES = tuple(
    VersionSource(f"{language}-{field}", Selector(extension=extension), partial(script_version, field=field), parse)
    for language, extension in (("groovy", ".gradle"), ("kotlin", ".kts"))
    for field, parse in (
        (TOOLCHAIN, parse_toolchain),
        (KOTLIN_TOOLCHAIN, parse_toolchain),
        (SOURCE_LEVEL, parse_script_level),
        (TARGET_LEVEL, parse_script_level),
        (RELEASE, parse_script_level),
    )
)

JAVA_TOOL = ToolDefinition(
    "java",
    "Java",
    presence_from=("maven", "gradle"),
    installation=InstallationPolicy(
        validate_request,
        (
            _POM_SOURCES + _SCRIPT_SOURCES,
            (VersionSource("daemon", Selector(filename="gradle-daemon-jvm.properties"), _daemon_file, parse_daemon),),
            (
                VersionSource("version-file", Selector(filename=".java-version"), _version_file, parse_version_file),
                VersionSource("sdkmanrc", SDKMANRC, partial(candidate, name="java"), parse_sdkman),
            ),
        ),
        VersionOperations(_intersect, _select),
    ),
)
