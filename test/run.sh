#!/usr/bin/env bash
# Offline tests for claude-usage. Fakes `curl` and `security` on PATH,
# so no network access and no real token are needed.
#
# Usage: test/run.sh
# jq filters use $ in single quotes on purpose.
# shellcheck disable=SC2016
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
script="$repo/skills/usage-meter/scripts/claude-usage"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

TOKEN=test-token-123
export FAKE_TOKEN=$TOKEN

# --- Fakes -----------------------------------------------------------------

mkdir "$work/bin"

# curl: check that the token comes on stdin and never in argv, then print
# FAKE_BODY and FAKE_STATUS the way `curl -w '\n%{http_code}'` would.
cat >"$work/bin/curl" <<'EOF'
#!/usr/bin/env bash
set -u
stdin=$(cat)
case "$*" in *"$FAKE_TOKEN"*) echo "fake curl: token in argv" >&2; exit 99 ;; esac
[[ $stdin == "Authorization: Bearer $FAKE_TOKEN" ]] \
  || { echo "fake curl: unexpected stdin: $stdin" >&2; exit 98; }
if [[ ${FAKE_CURL_EXIT:-0} != 0 ]]; then
  echo "curl: (7) Failed to connect" >&2
  exit "$FAKE_CURL_EXIT"
fi
printf '%s\n%s' "$FAKE_BODY" "$FAKE_STATUS"
EOF

# security (macOS Keychain): print FAKE_CREDS, or fail like a missing item.
cat >"$work/bin/security" <<'EOF'
#!/usr/bin/env bash
set -u
[[ -n ${FAKE_CREDS-} ]] || exit 44
printf '%s\n' "$FAKE_CREDS"
EOF

chmod +x "$work/bin/curl" "$work/bin/security"
export PATH="$work/bin:$PATH"

# Off macOS, the script reads this file.
creds_ok="{\"claudeAiOauth\":{\"accessToken\":\"$TOKEN\"}}"
printf '%s\n' "$creds_ok" >"$work/creds.json"
export CLAUDE_CREDENTIALS_FILE="$work/creds.json"
export FAKE_CREDS=$creds_ok

# --- Fixtures --------------------------------------------------------------

# Four meters and enabled spend. The session reset uses a -05:00 offset to
# test the conversion to UTC (2099-01-01T03:30:00Z).
body_full='{
  "five_hour": null,
  "tangelo": null,
  "limits": [
    {"kind": "session", "group": "session", "percent": 23, "percent_precise": 23.4,
     "severity": "normal", "resets_at": "2098-12-31T22:30:00.123456-05:00",
     "scope": null, "is_active": false},
    {"kind": "weekly_all", "group": "weekly", "percent": 61, "percent_precise": 61.2,
     "severity": "normal", "resets_at": "2099-01-05T07:00:00.190477+00:00",
     "scope": null, "is_active": false},
    {"kind": "weekly_scoped", "group": "weekly", "percent": 79, "percent_precise": 78.5,
     "severity": "warning", "resets_at": "2099-01-05T07:00:00.190700+00:00",
     "scope": {"model": {"id": null, "display_name": "Opus"}, "surface": null},
     "is_active": true},
    {"kind": "weekly_scoped", "group": "weekly", "percent": 5,
     "severity": "normal", "resets_at": null,
     "scope": {"model": null, "surface": {"display_name": "Cowork"}},
     "is_active": false}
  ],
  "meter": {"show_from": 70.0, "warning": 75.0, "critical": 90.0},
  "spend": {
    "used":  {"amount_minor": 600,  "currency": "USD", "exponent": 2},
    "limit": {"amount_minor": 5000, "currency": "USD", "exponent": 2},
    "percent": 12, "severity": "normal", "enabled": true, "disabled_reason": null
  }
}'
body_empty='{"limits": [], "spend": null}'
body_critical_spend_disabled='{
  "limits": [{"kind": "session", "group": "session", "percent": 95, "severity": "critical",
              "resets_at": "2099-01-01T00:00:00Z", "scope": null, "is_active": true}],
  "spend": {"used": {"amount_minor": 1000, "currency": "JPY", "exponent": 0},
            "limit": {"amount_minor": 1000, "currency": "JPY", "exponent": 0},
            "percent": 100, "severity": "critical", "enabled": false,
            "disabled_reason": "out_of_credits"}
}'

# --- Harness ---------------------------------------------------------------

pass=0
fail=0

# run [ARGS...]: run the script with FAKE_BODY and FAKE_STATUS from the
# environment. Sets $out, $err, and $code.
run() {
  code=0
  out=$("$script" "$@" 2>"$work/stderr") || code=$?
  err=$(<"$work/stderr")
  # jq on Windows ends lines with CRLF; compare the text without the CRs.
  out=${out//$'\r'/}
  err=${err//$'\r'/}
}

ok()  { pass=$((pass + 1)); echo "ok   $1"; }
bad() { fail=$((fail + 1)); echo "FAIL $1"; shift; printf '     %s\n' "$@"; }

# expect_code NAME WANT
expect_code() {
  if [[ $code == "$2" ]]; then ok "$1: exit $2"
  else bad "$1: exit $2" "got exit $code" "stdout: $out" "stderr: $err"; fi
}

# expect_jq NAME FILTER: FILTER must yield true on $out.
expect_jq() {
  if jq -e "$2" >/dev/null 2>&1 <<<"$out"; then ok "$1"
  else bad "$1" "filter: $2" "stdout: $out" "stderr: $err"; fi
}

# expect_match NAME REGEX: $out must match the extended regex.
expect_match() {
  if [[ $out =~ $2 ]]; then ok "$1"
  else bad "$1" "regex: $2" "stdout: $out"; fi
}

# expect_error NAME CODE [HTTP_STATUS]: a --json failure.
expect_error() {
  expect_code "$1" 1
  expect_jq "$1: error.code is $2" ".error.code == \"$2\" and .schema == \"claude-usage/v1\""
  expect_jq "$1: http_status" ".error.http_status == ${3:-null}"
  if [[ -n $err ]]; then ok "$1: message on stderr"; else bad "$1: message on stderr" "stderr empty"; fi
}

# --- Tests -----------------------------------------------------------------

export FAKE_STATUS=200 FAKE_BODY=$body_full

run --json
expect_code "json" 0
expect_jq "json: schema" '.schema == "claude-usage/v1"'
expect_jq "json: top-level keys" 'keys_unsorted == ["schema","as_of","status","limits","spend","thresholds"]'
expect_jq "json: status is worst severity" '.status == "warning"'
expect_jq "json: server order and kinds" '[.limits[].kind] == ["session","weekly_all","weekly_scoped","weekly_scoped"]'
expect_jq "json: labels" '[.limits[].label] == ["session","weekly","weekly Opus","weekly Cowork"]'
expect_jq "json: scope from model or surface" '[.limits[].scope] == [null,null,"Opus","Cowork"]'
expect_jq "json: percent_precise wins, percent is fallback" '[.limits[].percent] == [23.4,61.2,78.5,5]'
expect_jq "json: active" '[.limits[].active] == [false,false,true,false]'
expect_jq "json: offset converted to UTC" '.limits[0].resets_at == "2099-01-01T03:30:00Z"'
expect_jq "json: fractional seconds dropped" '.limits[1].resets_at == "2099-01-05T07:00:00Z"'
expect_jq "json: resets_in_seconds = resets_at - as_of" \
  '. as $d | all($d.limits[] | select(.resets_at); (.resets_at | fromdate) - ($d.as_of | fromdate) == .resets_in_seconds)'
expect_jq "json: resets_in is readable" '.limits[1].resets_in | test("^[0-9]+d( [0-9]+h)?$")'
expect_jq "json: null reset stays null" '.limits[3] | .resets_at == null and .resets_in_seconds == null and .resets_in == null'
expect_jq "json: spend amounts" '.spend.used == {amount: 6, currency: "USD", display: "USD 6.00"} and .spend.limit.display == "USD 50.00"'
expect_jq "json: thresholds" '.thresholds == {warning: 75, critical: 90}'
expect_jq "json: unknown null keys dropped" 'has("tangelo") | not'

run
expect_code "text" 0
expect_match "text: session line" $'(^|\n)session +23\\.4% +normal +resets in [0-9]+d( [0-9]+h)? \\(2099-01-01T03:30:00Z\\)'
expect_match "text: scoped line" $'(^|\n)weekly Opus +78\\.5% +warning +resets in '
expect_match "text: no reset time" $'(^|\n)weekly Cowork +5% +normal +-($|\n)'
expect_match "text: spend line" $'(^|\n)extra spend +12% +normal +USD 6\\.00 of USD 50\\.00($|\n)'

run --raw
expect_code "raw" 0
if [[ $(jq -S . <<<"$out") == "$(jq -S . <<<"$FAKE_BODY")" ]]; then ok "raw: same as the response"
else bad "raw: same as the response" "stdout: $out"; fi

FAKE_BODY=$body_critical_spend_disabled
run --json
expect_jq "critical: status" '.status == "critical"'
expect_jq "critical: zero-exponent money" '.spend.used.display == "JPY 1000"'
run
expect_match "critical: disabled spend reason" '\(disabled: out_of_credits\)'

FAKE_BODY=$body_empty
run --json
expect_code "empty" 0
expect_jq "empty: no limits, status normal" '.limits == [] and .status == "normal" and .spend == null'
run
expect_match "empty: text message" '^no usage meters in the response$'

FAKE_BODY='{"error":"expired"}' FAKE_STATUS=401
run --json
expect_error "401" unauthorized 401

FAKE_BODY='oops' FAKE_STATUS=500
run --json
expect_error "500" http_error 500

FAKE_STATUS=200
export FAKE_CURL_EXIT=7
run --json
expect_error "network" request_failed
unset FAKE_CURL_EXIT

FAKE_BODY='{"spend": null}'
run --json
expect_error "no limits" bad_response

FAKE_BODY='{"limits":[{"kind":"session","group":"session","percent":1,"severity":"normal","resets_at":"tomorrow","is_active":true}]}'
run --json
expect_error "bad timestamp" bad_response

FAKE_BODY='not json'
run --json
expect_error "not json" bad_response

FAKE_BODY=$body_full
FAKE_CREDS='' CLAUDE_CREDENTIALS_FILE="$work/missing.json" run --json
expect_error "no credentials" no_credentials

FAKE_CREDS='{"claudeAiOauth":{}}'
printf '%s\n' "$FAKE_CREDS" >"$work/notoken.json"
CLAUDE_CREDENTIALS_FILE="$work/notoken.json" run --json
expect_error "no token" no_credentials
FAKE_CREDS=$creds_ok

FAKE_BODY='{"error":"expired"}' FAKE_STATUS=401
run
expect_code "text error" 1
if [[ -z $out ]]; then ok "text error: stdout empty"; else bad "text error: stdout empty" "stdout: $out"; fi
FAKE_BODY=$body_full FAKE_STATUS=200

run --bogus
expect_code "bad flag" 2
run --json --raw
expect_code "two flags" 2
run --help
expect_code "help" 0
expect_match "help: usage text" 'Usage: claude-usage'

echo
echo "$pass passed, $fail failed"
(( fail == 0 ))
