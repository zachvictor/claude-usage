# claude-usage

Print your Claude plan usage as percentages, for people and for agents.

> **Unofficial.** This project is not made, endorsed, or supported by Anthropic. It reads an undocumented endpoint that can change or disappear without notice.

```
$ claude-usage
session       23.4%  normal   resets in 2h 41m (2026-12-14T21:00:00Z)
weekly        61.2%  normal   resets in 5d 12h (2026-12-20T07:00:00Z)
weekly Opus   78.5%  warning  resets in 5d 12h (2026-12-20T07:00:00Z)
extra spend   12%    normal   USD 6.00 of USD 50.00
```

The meters come from the server, so they differ by account.

## Requirements

- `bash`, `curl`, `jq`
- A logged-in Claude Code (`claude`). The script reads its OAuth token.
- macOS, Linux, or Windows with Git Bash. Only macOS is tested against the live endpoint (see [Notes](#notes)).

## Install

### As a command

Clone the repo, then link the script into a directory on your `PATH`:

```sh
git clone https://github.com/zachvictor/claude-usage.git
ln -s "$PWD/claude-usage/bin/claude-usage" ~/.local/bin/claude-usage
```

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

- `claude-usage`: one line per meter.
- `claude-usage --json`: normalized JSON for scripts and agents. See [JSON output](#json-output).
- `claude-usage --raw`: the raw API response.

## JSON output

`--json` prints one document with a stable shape. The text output renders from the same document. The example shows one of the four meters above.

```json
{
  "schema": "claude-usage/v1",
  "as_of": "2026-12-14T18:19:00Z",
  "status": "warning",
  "limits": [
    {
      "kind": "weekly_scoped",
      "group": "weekly",
      "label": "weekly Opus",
      "scope": "Opus",
      "percent": 78.5,
      "severity": "warning",
      "active": true,
      "resets_at": "2026-12-20T07:00:00Z",
      "resets_in_seconds": 477660,
      "resets_in": "5d 12h"
    }
  ],
  "spend": {
    "enabled": true,
    "disabled_reason": null,
    "percent": 12,
    "severity": "normal",
    "used": { "amount": 6, "currency": "USD", "display": "USD 6.00" },
    "limit": { "amount": 50, "currency": "USD", "display": "USD 50.00" }
  },
  "thresholds": { "warning": 75.0, "critical": 90.0 }
}
```

### Fields

| Field                        | Meaning                                                                                                  |
|------------------------------|----------------------------------------------------------------------------------------------------------|
| `schema`                     | The schema version. A change that breaks the shape gets a new version.                                   |
| `as_of`                      | The time of the request, in UTC. `resets_in_seconds` counts from this time.                              |
| `status`                     | The worst `severity` of all limits and of enabled spend: `normal`, `warning`, `critical`, or `unknown`.  |
| `limits[]`                   | One entry per meter, in the server's order. Empty when the account has no meters.                        |
| `limits[].kind`              | The meter type, such as `session`, `weekly_all`, or `weekly_scoped`. Use this field to classify a meter. |
| `limits[].group`             | The meter group, such as `session` or `weekly`.                                                          |
| `limits[].label`             | A display label: the group, and the scope if there is one. Do not parse it.                              |
| `limits[].scope`             | The model or surface that a scoped meter applies to, or `null`.                                          |
| `limits[].percent`           | The share of the window used, 0 to 100, with one decimal place when the server sends it.                 |
| `limits[].severity`          | The server's grade for the meter: `normal`, `warning`, or `critical`.                                    |
| `limits[].active`            | `true` for the meter that the server picks as the headline.                                              |
| `limits[].resets_at`         | The time the window resets, in UTC, to the second. `null` when unknown.                                  |
| `limits[].resets_in_seconds` | The seconds from `as_of` to `resets_at`.                                                                 |
| `limits[].resets_in`         | The same interval for a person to read, such as `5d 12h` or `42m`.                                       |
| `spend`                      | Extra-usage spend, or `null` when the account has none.                                                  |
| `spend.enabled`              | `true` when extra usage can pay for requests now. When `false`, `disabled_reason` tells why.             |
| `spend.used`, `spend.limit`  | Money as a decimal `amount` in major units, a `currency`, and a `display` string.                        |
| `thresholds`                 | The percentages where the server's meters change to `warning` and `critical`.                            |

### Errors

With `--json`, a failure still prints JSON on stdout, and the exit status is 1. The message also goes to stderr.

```json
{
  "schema": "claude-usage/v1",
  "error": { "code": "unauthorized", "message": "HTTP 401 (...)", "http_status": 401 }
}
```

The error codes:

- `missing_dependency`: `jq` or `curl` is not installed.
- `no_credentials`: no Claude Code token. Run `claude` and log in.
- `unauthorized`: HTTP 401 or 403. The token probably expired. Run `claude` once.
- `http_error`: another HTTP status.
- `request_failed`: a network error or a timeout.
- `bad_response`: the response has a shape that the script cannot read.

A caller can test for the `error` key, or test the exit status.

### Example: an agent check

```sh
claude-usage --json | jq -r '.limits[] | select(.severity != "normal") | "\(.label): \(.percent)%, resets in \(.resets_in)"'
```

## Notes

- On macOS, the token comes from the Keychain item `Claude Code-credentials`. The first run can show a Keychain prompt.
- On Linux and Windows, the token comes from `~/.claude/.credentials.json` (override with `CLAUDE_CREDENTIALS_FILE`). Nobody has tested this path against the live endpoint yet.
- CI runs offline tests (`test/run.sh`) on Linux, macOS, and Windows (Git Bash). On Windows, the output has CRLF line endings, from jq.
- The script sends one request, to `api.anthropic.com`. It does not store, cache, or print the token, and it keeps the token out of the process list.
- The endpoint (`/api/oauth/usage`) is undocumented. If the response drops `limits[]`, `--json` reports `bad_response` rather than guess.
- The script does not refresh the token. If it expires, run `claude` once.

## License

[MIT](LICENSE)
