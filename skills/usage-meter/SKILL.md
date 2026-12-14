---
name: usage-meter
description: Check the user's Claude plan usage. Reports each limit (session, weekly, per-model weekly) as a percentage, its severity, and its reset time, plus extra-usage spend.
when_to_use: Use when the user asks about their Claude usage, limits, quota, or remaining budget, or when they will reset. Also use before a long or expensive task (a large refactor, a multi-agent workflow, a long loop) to decide whether to proceed, pace the work, or warn the user. Use after a rate-limit error to report when work can resume.
allowed-tools: Bash("${CLAUDE_SKILL_DIR}/scripts/claude-usage" *)
license: MIT
---

# Check Claude plan usage

Run the script with `--json`:

```sh
"${CLAUDE_SKILL_DIR}/scripts/claude-usage" --json
```

The script is read-only. It sends one request to `api.anthropic.com` with the Claude Code token that is already on this machine. It does not print the token.

## Read the result

- `status` is the worst severity of all meters: `normal`, `warning`, `critical`, or `unknown`. Read it first.
- `limits[]` holds one entry per meter, in the server's order.
  - Classify a meter on `kind` (`session`, `weekly_all`, `weekly_scoped`), never on `label`.
  - `scope` names the model or surface of a scoped meter, such as `Fable`.
  - `percent` is the share of the window used, 0 to 100.
  - `severity` is the server's grade. Use it as given; do not grade `percent` yourself.
  - `active: true` marks the meter that the server shows as the headline.
  - `resets_in` is ready to quote to the user. `resets_in_seconds` is for arithmetic.
- `spend` is extra usage that pays after the plan limits run out. `null` means the account has none. When `spend.enabled` is `false`, `spend.disabled_reason` tells why.
- The full field reference is in `${CLAUDE_PLUGIN_ROOT}/README.md`, section "JSON output".

## Act on the result

- Report usage in one or two lines: the meters at `warning` or `critical`, or the active meter if all are `normal`. Include the reset time.
- Before a long task, if a meter that applies to the current model is at `warning` or `critical`, tell the user and ask whether to proceed. Quote the percentage and the reset time.
- A `weekly_scoped` meter applies only to the model in its `scope`. A cheaper model can still have room.

## Errors

On failure the script prints `{"error": {"code", "message", "http_status"}}` and exits 1. Tell the user what to do:

- `no_credentials`: Claude Code is not logged in on this machine. Ask the user to run `claude` and log in.
- `unauthorized`: the token expired. Ask the user to run `claude` once to refresh it, then retry.
- `missing_dependency`: install the program named in `message` (`jq` or `curl`).
- `request_failed`, `http_error`: a network or server problem. Retry once, then report the message.
- `bad_response`: the undocumented endpoint changed shape. Report the message; do not guess the numbers.

On macOS, the first run can show a Keychain prompt. The user must allow access.

Use `--raw` only when the user asks for the raw API response.
