# Rule patterns

The examples use fictional tools and the [illustrative basenames](verification.md#example-inputs). In the checkout, locate the definitions of the named symbols and follow the existing import conventions. Each example supplies a display label for prompts and an ID for evidence ownership, policy lookup, and Mise requests.

## Install a tool detected by a marker

The `lintkit-marker` example supplies presence. The evaluator records the matched path without reading its contents. Registry validation requires each installation policy to accept `LATEST`.

```python
def detect_lintkit(entry, reader):
    return (("lintkit", Evidence(entry.relative_path)),)


LINTKIT = ToolDefinition(
    id="lintkit",
    label="LintKit",
    presence=(
        Rule(
            id="lintkit-marker",
            selectors=(Selector(filename="lintkit-marker"),),
            evaluate=detect_lintkit,
        ),
    ),
    installation=InstallationPolicy(validate_request=lambda value: value == LATEST),
)
```

## Report a workflow and share its presence

The `forge-addon-marker` example identifies the addon. Omitting `installation` keeps it in the evidence report without adding a Mise request. If the addon independently establishes that Forge is needed, declare `presence_from=("forge-addon",)` on Forge. The receiver needs its own detection rule or version selector to carry that sharing declaration.

```python
def detect_forge_addon(entry, reader):
    return (("forge-addon", Evidence(entry.relative_path)),)


FORGE_ADDON = ToolDefinition(
    id="forge-addon",
    label="Forge Addon",
    presence=(
        Rule(
            id="forge-addon-marker",
            selectors=(Selector(filename="forge-addon-marker"),),
            evaluate=detect_forge_addon,
        ),
    ),
)
```

Sharing preserves the original observation. A receiving tool can infer presence from it. The resolver uses a version declaration only for its declaring tool, even when the receiver has a source with the same local ID. Sharing is direct, so declare each relationship that the receiving tool needs.

## Extract version evidence

The [Forge version examples](verification.md#example-inputs) use the same extraction shape. The extractor receives the matched entry and its reader. Preserve the raw declaration for diagnostics. Omit absent values and leave read failures to the reader. An extracted value still identifies the tool when the parser later rejects its syntax.

```python
def extract_version_text(entry, reader):
    value = reader.read_text(entry)
    if value is None or not value.strip():
        return None
    return Evidence(entry.relative_path, value=value)
```

For a structured declaration, use the matched-entry reader that understands its format. Record the selected field as a tuple of keys in `Evidence.field`. If a new reader is genuinely needed, preserve bounded reads, per-entry reuse, and diagnostics. Use the observed entry path for every result. The registry compiles each `VersionSource` into a detection rule and attaches the declaring tool and local source ID, so the extractor only supplies the observation.

## Register the definition

Add the new definition to the sequence used to construct `BUILTIN_REGISTRY`. Give each tool a unique ID and each source a unique local ID within its tool, registered in exactly one tier. Keep ordinary evidence collection on the existing `detect(inventory, rules)` entry point. The rule registry derives the detection view consumed by that entry point, while its installation policy provides the request behavior used by the shared resolver and writer.
