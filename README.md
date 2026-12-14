# claude-usage

Print your Claude plan usage as percentages, for people and for agents.

> **Unofficial.** This project is not made, endorsed, or supported by Anthropic. It wraps Claude Code's own `/usage` command, whose output can change in any release.

```
$ claude-usage
Current session            23%  normal   resets in 2h 30m (2026-12-14T23:30:00Z)
Current week (all models)  61%  normal   resets in 5d 10h (2026-12-20T07:00:00Z)
Current week (Opus)        78%  warning  resets in 5d 9h (2026-12-20T06:59:00Z)
```

The limits come from your account, so they differ by plan.

## Why `/usage`

`/usage` gives the most detailed usage data that is available without an API key, through Claude Code itself:

- It shows each limit, including the per-model weekly limits (for example, `Current week (Opus)`), with its reset time.
- The status line data that Claude Code passes to scripts has only the 5-hour and 7-day limits, and only on some plans.
- Other usage tools read the Claude Code OAuth token and call an undocumented endpoint. [Anthropic's terms](https://code.claude.com/docs/en/legal-and-compliance#authentication-and-credential-use) limit subscription credentials to Claude Code and Anthropic's own apps. This tool never touches the token: Claude Code makes the request, as it does for `/usage` in a session. It is designed to stay within those terms, but Anthropic has not reviewed it.

## How it works

The script runs `claude -p "/usage"`, the `/usage` command in Claude Code's print mode, and parses the text.

- It calls no endpoint and never reads your credentials. Claude Code does both, as it does for `/usage` in a session.
- It makes no model call. `/usage` is a local command. The script also names a model that does not exist, so a release that sent `/usage` to a model would fail at no cost. It then reports `not_local_command`.
- It saves no session (`--no-session-persistence`). It runs from the temp directory, so no project settings apply.
- It takes a few seconds, because it starts Claude Code.

## Requirements

- Python 3.9 or later, with no third-party packages. Apple's `/usr/bin/python3` (Command Line Tools) is 3.9.
- Claude Code (`claude`) on the `PATH`, logged in.

## Install

### As a command

Clone the repo, then link the script into a directory on your `PATH`:

```sh
git clone https://github.com/zachvictor/claude-usage.git
ln -s "$PWD/claude-usage/bin/claude-usage" ~/.local/bin/claude-usage
```

On Windows, run the script with Python: `py claude-usage\skills\usage-meter\scripts\claude-usage`. A Windows checkout makes `bin\claude-usage` a plain text file, not a link.

### As a Claude Code plugin

The repo is also a plugin marketplace. The plugin `usage-meter` gives Claude a skill that runs the script, so Claude can check your usage before a long task or tell you when a limit resets. In Claude Code:

```
/plugin install usage-meter --marketplace zachvictor/claude-usage
```

On Claude Code releases before 2.1.275, use two steps:

```
/plugin marketplace add zachvictor/claude-usage
/plugin install usage-meter@claude-usage
```

While the plugin is enabled, the `claude-usage` command is also on the `PATH` of Claude's Bash tool.

## Usage

- `claude-usage`: one line per limit.
- `claude-usage --json`: normalized JSON for scripts and agents. See [JSON output](#json-output).
- `claude-usage --raw`: the full `/usage` text, which also lists what contributes to your usage.

## Thresholds

The script grades each limit as `normal`, `warning`, or `critical`. These grades are the script's, not Anthropic's. By default a limit is `warning` from 75% and `critical` from 90%. Those values match what Anthropic's usage data sent for one account in 2026-12. They are an approximation of Claude's own meters, not a guarantee.

To change them, write a JSON file at `~/.config/claude-usage/config.json` (or `$XDG_CONFIG_HOME/claude-usage/config.json`). To use another path, set `CLAUDE_USAGE_CONFIG`.

```json
{
  "_comment": "Keys that start with an underscore are comments.",
  "default": { "warning": 70 },
  "kinds": { "session": { "warning": 85, "critical": 95 } },
  "scopes": { "Opus": { "warning": 60, "critical": 80 } }
}
```

The most specific setting wins, in this order:

1. The built-in values: warning 75, critical 90.
2. `default`: applies to every limit.
3. `kinds.<kind>`: applies to one kind of limit: `session`, `weekly_all`, or `weekly_scoped`.
4. `scopes.<scope>`: applies to one model, such as `Opus`.

A level can set `warning`, `critical`, or both. A key that a level leaves out comes from the level above. A limit is at a severity when its percentage is at or above that threshold.

The script checks the file before it runs Claude Code. An unknown key, a value outside 0 to 100, or a warning above its critical is an error (`config_error`). The script never falls back to the defaults silently.

## JSON output

`--json` prints one document with a stable shape. The text output renders from the same document.

```json
{
  "schema": "claude-usage/v2",
  "as_of": "2026-12-14T21:00:00Z",
  "status": "warning",
  "limits": [
    {
      "kind": "weekly_scoped",
      "group": "weekly",
      "label": "Current week (Opus)",
      "scope": "Opus",
      "percent": 78,
      "severity": "warning",
      "thresholds": { "warning": 75, "critical": 90 },
      "resets_at": "2026-12-20T06:59:00Z",
      "resets_in_seconds": 467940,
      "resets_in": "5d 9h",
      "resets_text": "Dec 20 at 6:59am (UTC)"
    }
  ],
  "unparsed": [],
  "grading": { "source": "built-in", "config_file": null },
  "source": { "command": "claude -p /usage", "claude_version": "2.1.330" }
}
```

### Fields

| Field                        | Meaning                                                                                                    |
|------------------------------|------------------------------------------------------------------------------------------------------------|
| `schema`                     | The schema version. A change that breaks the shape gets a new version.                                     |
| `as_of`                      | The time of the check, in UTC. `resets_in_seconds` counts from this time.                                  |
| `status`                     | The worst severity: `normal`, `warning`, `critical`, or `unknown` (when `unparsed` is not empty).          |
| `limits[]`                   | One entry per limit, in the order of `/usage`. Empty when the account has no plan limits.                  |
| `limits[].kind`              | The limit type: `session`, `weekly_all`, or `weekly_scoped`. Use this field to classify a limit.           |
| `limits[].group`             | `session` or `weekly`.                                                                                     |
| `limits[].label`             | The label from `/usage`, such as `Current week (Opus)`. Do not parse it.                                   |
| `limits[].scope`             | The model that a scoped limit applies to, or `null`.                                                       |
| `limits[].percent`           | The share of the window used, 0 to 100, as `/usage` prints it (usually a whole number).                    |
| `limits[].severity`          | The script's grade: `normal`, `warning`, or `critical`. See [Thresholds](#thresholds).                     |
| `limits[].thresholds`        | The `warning` and `critical` values that applied to this limit, after the cascade.                         |
| `limits[].resets_at`         | The time the window resets, in UTC, to the minute. `null` when the script cannot read the time.            |
| `limits[].resets_in_seconds` | The seconds from `as_of` to `resets_at`.                                                                   |
| `limits[].resets_in`         | The same interval for a person to read, such as `5d 9h` or `42m`.                                          |
| `limits[].resets_text`       | The reset time as `/usage` printed it, or `null`.                                                          |
| `unparsed[]`                 | Lines that mention "% used" in a form the script does not know. A format change shows up here.             |
| `grading`                    | Where the thresholds came from: `source` is `built-in` or `config`, and `config_file` is the path or null. |
| `source`                     | The command that produced the data, and the Claude Code version.                                           |

### Errors

With `--json`, a failure still prints JSON on stdout, and the exit status is 1. The message also goes to stderr.

```json
{
  "schema": "claude-usage/v2",
  "error": { "code": "claude_failed", "message": "claude -p /usage reported an error: ..." }
}
```

The error codes:

- `missing_dependency`: `claude` is not on the `PATH`.
- `claude_failed`: Claude Code could not run `/usage`, for example because it is not logged in.
- `not_local_command`: Claude Code did not run `/usage` as a local command. No model call was made.
- `bad_response`: Claude Code returned output that the script cannot read.
- `config_error`: the threshold config is invalid. The message names the file and the setting.

A caller can test for the `error` key, or test the exit status.

### Example: an agent check

```sh
claude-usage --json | jq -r '.limits[] | select(.severity != "normal") | "\(.label): \(.percent)%, resets in \(.resets_in)"'
```

## Development

The tools are [uv](https://docs.astral.sh/uv/), [ruff](https://docs.astral.sh/ruff/), and [ty](https://docs.astral.sh/ty/). `.python-version` pins development to the floor in `requires-python`, and CI checks that the two agree.

```sh
uv sync
uv run ruff format && uv run ruff check
uv run ty check skills/usage-meter/scripts/claude-usage test
uv run python -m unittest discover -s test
```

CI runs the tests on Linux, macOS, and Windows, with Python 3.9 and 3.15. The tests never run the real `claude`.

## License

[MIT](LICENSE)
