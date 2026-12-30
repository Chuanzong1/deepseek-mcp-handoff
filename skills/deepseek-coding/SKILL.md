---
name: deepseek-coding
description: Consider DeepSeek MCP collaboration for substantial, clearly scoped coding implementations, refactors, bug fixes and tests to reduce Codex usage. Keep small edits with GPT; do not delegate every task.
---

Use the globally installed `deepseek-coding` MCP `implement_task` tool when delegating implementation is likely to save more Codex work than context preparation and patch acceptance cost.

Handle small, obvious edits, questions and brief local fixes directly with GPT. Consider collaboration for a larger feature, substantial refactor, repetitive multi-file implementation, or a bug fix with enough diagnostic evidence. Scope clarity and expected savings matter more than line count. Ambiguous tasks need focused investigation first. Respect the user's choice to use GPT alone or explicitly use DeepSeek.

Codex owns requirement understanding, dispatch, all project edits, and necessary acceptance. DeepSeek supplies proposed implementation and tests. Do not initiate multi-model discussions or separate duplicate reviews.

For a delegated task, provide the actual absolute `project_root`, explicit project-relative `files` with optional line ranges, allowed absent `new_files`, concise project rules in `constraints`, and observable `acceptance`. Include necessary AGENTS.md instructions in constraints yourself: the service deliberately does not read instruction/configuration/secret directories. Bundle the implementation and meaningful tests into one bounded request. Never send credentials. Source code is transmitted to DeepSeek API.

The tool accepts at most 16 selections, 60 KB of task context, and 6,000 output tokens. Default `effort="none"`; choose `"low"` for substantial reasoning. It only proposes patches; suggested tests have not been executed. No deletions or renames are supported; handle those locally when required. Do not load whole repositories, repeat full files, or retry identical successful requests.

Apply a returned complete patch using the normal local editing tools after checking paths, current source and key behavior. `base_sha256` records raw original bytes (null for an absent file). Recheck if files changed. A unified diff may need a patch-file adapter or normal apply_patch format conversion; do not silently overwrite user changes. Run relevant acceptance checks and inspect failures. One focused follow-up with refreshed code and bounded failure feedback is reasonable; repeated failures should cause local handling or a revised task scope, not a loop. Explain an explicit needs_context request if it cannot be resolved independently.

If the tool is unavailable or its key is missing, report that limitation briefly and continue authorized local work when practical. Do not read authentication files or key values. Key setup and usage comparison instructions are in `E:/vs_projects/codex-deepseek/README.md`; read only when needed. For an A/B trial use `experiment_id` matching the comparison script's printed run ID. Subscription percentage changes are a coarse account-wide measurement, not exact per-tool billing.
