"""The Python range that a `setup.py` states as a plain value, read without running the script."""

import ast
import warnings

from repotainer.detection.model import EntryReader, Evidence
from repotainer.scanning.inventory import InventoryEntry

_FIELD = "python_requires"


def python_requires(entry: InventoryEntry, reader: EntryReader) -> Evidence | None:
    """Extract the `python_requires` argument of `setup()`. Code that only Python can evaluate stays as written."""
    text = reader.read_text(entry)
    if text is None or _FIELD not in text:
        return None
    try:
        with warnings.catch_warnings():
            # Old scripts often contain escapes that Python warns about.
            warnings.simplefilter("ignore")
            tree = ast.parse(text.removeprefix("\ufeff"))
            values = {_plain_value(node, tree) for node in _arguments(tree)}
    except SyntaxError, ValueError, RecursionError, MemoryError:
        # Python 2 scripts end up here too.
        return None
    # Several calls with different values depend on a condition in the script.
    value = values.pop() if len(values) == 1 else ""
    return Evidence(entry.relative_path, ("setup", _FIELD), value) if value.strip() else None


def _arguments(tree: ast.Module) -> list[ast.expr]:
    return [
        keyword.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and (
            (isinstance(node.func, ast.Name) and node.func.id == "setup")
            or (isinstance(node.func, ast.Attribute) and node.func.attr == "setup")
        )
        for keyword in node.keywords
        if keyword.arg == _FIELD
    ]


def _plain_value(node: ast.expr, tree: ast.Module) -> str:
    """Return a string, following a name that the script sets once, or the source of any other expression."""
    if isinstance(node, ast.Name):
        name = node.id
        bindings = sum(
            isinstance(item, ast.Name) and item.id == name and not isinstance(item.ctx, ast.Load)
            for item in ast.walk(tree)
        )
        found = [
            item.value
            for item in tree.body
            if isinstance(item, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == name for target in item.targets)
        ]
        if bindings == 1 and len(found) == 1:
            node = found[0]
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else ""
    return ast.unparse(node)
