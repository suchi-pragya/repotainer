---
name: repotainer-add-tool
description: Add or extend a built-in tool rule in Repotainer. Use for repository evidence detection, version sources and precedence, and rules that generate Mise requests.
metadata:
  version: "1.1.0"
---

# Add a tool to Repotainer

Identify the tool, the repository evidence to support, and whether detecting the tool should request its installation. Treat presence and version evidence separately. A workflow marker can establish presence even when it contains no usable version.

1. **Define the evidence.** For each source, specify the match, the value or field to extract, and the formats that source actually uses. Give version sources priority only when there is a reason to trust one over another. If there is no established preference, use the same tier.
2. **Locate the integration points by symbol.** Search the checkout for `ToolDefinition`, `ToolRegistry`, and `BUILTIN_REGISTRY`. Follow their use in the current implementation before editing. Add a tool definition and register it explicitly. Read [Rule patterns](references/rule-patterns.md) for registration, extraction, and sharing examples.
3. **Choose the installation behavior.** Omit the installation policy for detection-only tools. An installable presence-only tool can use a policy that accepts `latest`. For version evidence, read [Version formats and precedence](references/version-formats.md). Keep tool-specific syntax and request validation in the rule's policy and use the shared resolver, CLI, and writer for normal operation.
4. **Verify through the normal entry point.** Use [Verification](references/verification.md) to test the evidence, resolved requests, and parsed generated Mise table. Update the relevant contributor documentation and the landing page's supported-tools list to reflect the evidence readers actually support.

Adapt the bundled examples to the target tool's actual formats. If its version semantics or installation target remain uncertain, resolve that uncertainty before claiming support. Report what the tests verified and whether installation was exercised.
