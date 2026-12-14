---
name: usage-meter
description: Check the user's Claude plan usage. Reports each limit (session, weekly, per-model weekly) as a percentage, a severity, and a reset time.
when_to_use: Use when the user asks about their Claude usage, limits, quota, or remaining budget, or when they will reset. Also use before a long or expensive task (a large refactor, a multi-agent workflow, a long loop) to decide whether to proceed, pace the work, or warn the user. Use after a rate-limit error to report when work can resume.
allowed-tools: Bash("${CLAUDE_SKILL_DIR}/scripts/claude-usage" *)
license: MIT
---

# Check Claude plan usage

Run the script with `--json`:

```sh
"${CLAUDE_SKILL_DIR}/scripts/claude-usage" --json
```

The script runs Claude Code's own `/usage` command in print mode and parses its text. It calls no endpoint and never reads credentials. It makes no model call: if `/usage` ever stopped being a local command, the script fails with `not_local_command` instead of spending usage. It takes a few seconds.

## Read the result

- `status` is the worst severity: `normal`, `warning`, `critical`, or `unknown`. Read it first.
- `limits[]` holds one entry per limit, in the order of `/usage`.
  - Classify a limit on `kind` (`session`, `weekly_all`, `weekly_scoped`), not on `label`.
  - `scope` names the model of a scoped limit, such as `Fable`.
  - `percent` is the share of the window used, 0 to 100.
  - `severity` comes from `thresholds`, which this script applies. They are not Anthropic's grades. `grading.source` says whether they are built-in (warning 75, critical 90) or from the user's config.
  - `resets_in` is ready to quote to the user. `resets_in_seconds` is for arithmetic.
- `unparsed` lists lines that look like usage but that the script cannot read. If it is not empty, `status` is at least `unknown`. Show those lines to the user as they are.
- The full field reference is in `${CLAUDE_PLUGIN_ROOT}/README.md`, section "JSON output".

## Act on the result

- Report usage in one or two lines: the limits at `warning` or `critical`, or the highest one if all are `normal`. Include the reset time.
- Before a long task, if a limit that applies to the current model is at `warning` or `critical`, tell the user and ask whether to proceed. Quote the percentage and the reset time.
- A `weekly_scoped` limit applies only to the model in its `scope`. Another model can still have room.

## Errors

On failure the script prints `{"error": {"code", "message"}}` and exits 1. Tell the user what to do:

- `missing_dependency`: `claude` is not on the `PATH`.
- `claude_failed`: Claude Code could not run `/usage`, for example when it is not logged in. Ask the user to run `claude` and log in.
- `not_local_command`: this Claude Code release did not run `/usage` locally. Report the message.
- `bad_response`: Claude Code returned output that the script cannot read. Report the message.
- `config_error`: the user's threshold config is invalid. Report the message; it names the file and the setting.

Use `--raw` only when the user asks for the full `/usage` text, which also lists what contributes to their usage.
