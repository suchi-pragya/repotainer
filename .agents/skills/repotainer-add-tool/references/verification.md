# Verify a tool rule

## Use isolated fixtures

Create a temporary project using the [inline inputs](#example-inputs) or equivalent values for the real tool. Register the test definitions in a `ToolRegistry` and use the registry's compiled rules with `detect` on the completed inventory. For end-to-end coverage, inject that registry at the CLI's test boundary and use the normal CLI entry point. Parse the generated Mise tool table and assert the requested key and string value. Use dry-run to check proposed content and verify that the temporary project remains unchanged.

## Example inputs

These names and values describe hypothetical entries in a temporary project. Marker contents are irrelevant because the detection rules only match their names.

| Example basename | Contents |
| --- | --- |
| `lintkit-marker` | Empty marker. |
| `forge-addon-marker` | Empty marker. |
| `forge-versions` | `2.4.0,2.4.3` |
| `forge-pin` | `2.4.0` |

## Exercise the meaningful outcomes

| Case | Fixture or action | Expected result |
| --- | --- | --- |
| Presence without version | Use the `lintkit-marker` example alone. | Report LintKit presence and request `latest`. The marker contents are never read. |
| Detection only and shared presence | Use the `forge-addon-marker` example alone with both Forge definitions registered. | Report the addon and Forge. Request `latest` for Forge, with no addon entry in the generated tool table. |
| Compatible exact pin | Combine the `forge-versions` and `forge-pin` examples. | Request `2.4.0`. The higher-tier source also allows `2.4.3`, but the exact pin is compatible. |
| Conflict resolved by precedence | Replace the temporary project's pin with `2.5.0`. | Request `2.4.3` from the higher tier and report the pin set aside. |
| Highest tier is unusable | Replace the temporary project's allowed releases with `invalid` and keep the original pin. | Warn about the invalid declaration and request `2.4.0`. |
| No usable version | Use an invalid pin alone for an installable tool. | Warn and request `latest`. |
| Same-tier conflict | Keep the allowed releases at the scan root and add a nested copy containing only `2.5.0`. | Offer `2.4.3` and `2.5.0` with their source paths and the explicit `latest` option when prompting. Without terminal stdin and stderr, report the candidates and exit 2 before generating a scaffold. |

For an actual tool, add cases for the formats it claims to support, including meaningful boundary cases for ranges or prereleases. Cover missing or blank values, invalid syntax, recognized unsupported syntax, and read failures separately when relevant. If version evidence is shared, verify that the receiver uses it only to infer presence even when its rule uses the same local source ID. Reverse observation order in conflict fixtures that exercise deterministic choice ordering.

Put the tool's tests in `tests/tools/test_<tool ID>.py`, using the fixtures in `tests/support.py`. `tests/tools/test_contract.py` checks the rules shared by every registered tool and fails if that file is missing. Do not assert which release of a tool is newest.

Run the relevant detector, resolver, and CLI tests, then run the repository's normal behavior and static checks. A parsed tool table proves what Repotainer requested. Installation of that request is a separate verification.
