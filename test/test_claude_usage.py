"""Unit tests for claude-usage. Run: python3 -m unittest discover -s test

The tests never run the real `claude`: they replace the runner or the fetch.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
from typing import Any
from unittest import mock

SCRIPT = Path(__file__).resolve().parent.parent / "skills" / "usage-meter" / "scripts" / "claude-usage"
_loader = SourceFileLoader("claude_usage", str(SCRIPT))
_spec = spec_from_loader("claude_usage", _loader)
assert _spec is not None
cu = module_from_spec(_spec)
_loader.exec_module(cu)

NOW = datetime(2026, 12, 14, 21, 0, 0, tzinfo=timezone.utc)

USAGE_TEXT = """You are currently using your subscription to power your Claude Code usage

Current session: 23% used · resets 11:30pm (UTC)
Current week (all models): 61% used · day 4 of 7 · resets Dec 20 at 7am (UTC)
Current week (Opus): 78% used · resets Dec 20 at 6:59am (UTC)
Current week (Sonnet only): 95.5% used · resets Dec 20, 2026 at 7am (UTC)
Usage credits: 12% used · $6.00 / $50.00

What's contributing to your usage?
Last 24h · 3771 requests · 4 sessions
  84%  Start fresh when you switch tasks · run /clear
"""


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=timezone.utc)


class ParseResetTest(unittest.TestCase):
    def test_forms(self) -> None:
        cases = {
            "Dec 20 at 6:59am (UTC)": utc(2026, 12, 20, 6, 59),
            "Dec 20 at 7am (UTC)": utc(2026, 12, 20, 7, 0),
            "Dec 20 at 12am (UTC)": utc(2026, 12, 20, 0, 0),
            "Dec 20 at 12pm (UTC)": utc(2026, 12, 20, 12, 0),
            "Dec 20, 2027 at 7am (UTC)": utc(2027, 12, 20, 7, 0),
            "11:30pm (UTC)": utc(2026, 12, 14, 23, 30),
            "8pm (UTC)": utc(2026, 12, 15, 20, 0),  # Earlier today, so tomorrow.
            "Jan 2 at 7am (UTC)": utc(2027, 1, 2, 7, 0),  # Past this year, so next year.
            "Dec 14 at 1am (UTC)": utc(2026, 12, 14, 1, 0),  # Hours ago: same year, not next.
            "December 20th, 2027, 7 a.m. UTC": utc(2027, 12, 20, 7, 0),
            "on Sat, Dec 20 at 07:00 (GMT)": utc(2026, 12, 20, 7, 0),
            "dec 20 at 6.59PM (utc+00:00)": utc(2026, 12, 20, 18, 59),
            "tomorrow at 9am (UTC)": utc(2026, 12, 15, 9, 0),
            "today at 11pm (Etc/UTC)": utc(2026, 12, 14, 23, 0),
            "in 3 hours": utc(2026, 12, 15, 0, 0),
            "in 3d 4h": utc(2026, 12, 18, 1, 0),
            "in 2 hours 30 min": utc(2026, 12, 14, 23, 30),
        }
        for text, want in cases.items():
            with self.subTest(text=text):
                self.assertEqual(cu.parse_reset(text, NOW), want)

    def test_unknown_forms(self) -> None:
        for text in [
            "Dec 20 at 7am (Pacific/Honolulu)",
            "Foo 20 at 7am (UTC)",
            "Feb 30 at 7am (UTC)",
            "Dec 20 at 7am",
            "Dec 20 (UTC)",  # A day, not an hour.
            "Dec 20 at 7am (UTC+5)",
            "Dec 20 at 7am PST (UTC-8)",
            "Dec 20 at 13pm (UTC)",
            "Dec 20 at 7:75am (UTC)",
            "in a while",
        ]:
            with self.subTest(text=text):
                self.assertIsNone(cu.parse_reset(text, NOW))


class DurationTest(unittest.TestCase):
    def test_duration(self) -> None:
        for seconds, want in [
            (0, "now"),
            (-5, "now"),
            (30, "<1m"),
            (125, "2m"),
            (3 * 3600 + 120, "3h 2m"),
            (5 * 86400 + 9 * 3600 + 59 * 60, "5d 9h"),
            (86400, "1d"),
        ]:
            with self.subTest(seconds=seconds):
                self.assertEqual(cu.duration(seconds), want)


class ParseUsageTest(unittest.TestCase):
    def test_limits(self) -> None:
        limits, unparsed = cu.parse_usage(USAGE_TEXT, NOW)
        self.assertEqual(
            [(lim["kind"], lim["group"], lim["scope"]) for lim in limits],
            [
                ("session", "session", None),
                ("weekly_all", "weekly", None),
                ("weekly_scoped", "weekly", "Opus"),
                ("weekly_scoped", "weekly", "Sonnet"),
            ],
        )
        self.assertEqual([lim["percent"] for lim in limits], [23, 61, 78, 95.5])
        self.assertEqual(limits[0]["resets_at"], "2026-12-14T23:30:00Z")
        self.assertEqual(limits[0]["resets_in_seconds"], 9000)
        self.assertEqual(limits[0]["resets_in"], "2h 30m")
        self.assertEqual(limits[2]["resets_text"], "Dec 20 at 6:59am (UTC)")
        self.assertEqual(limits[1]["resets_text"], "Dec 20 at 7am (UTC)")
        self.assertEqual(unparsed, ["Usage credits: 12% used · $6.00 / $50.00"])

    def test_no_limits(self) -> None:
        self.assertEqual(cu.parse_usage("You are using an API key.\n", NOW), ([], []))

    def test_unknown_reset_keeps_limit(self) -> None:
        limits, unparsed = cu.parse_usage("Current week (all models): 5% used · resets soon\n", NOW)
        self.assertEqual(unparsed, [])
        self.assertIsNone(limits[0]["resets_at"])
        self.assertEqual(limits[0]["resets_text"], "soon")

    def test_supple_lines(self) -> None:
        for line, want in {
            "  current  week (Fable):57 %  used · day 4 of 7 · resets Dec 20 at 7am (UTC)": ("Fable", 57),
            "Current week (all models): 57% used • resets Dec 20 at 7am (UTC)": (None, 57),
            "Current week: 57% used | next reset: Dec 20 at 7am (UTC)": (None, 57),
            "Current week (Opus only): about 12.5% used so far · resets Dec 20 at 7am (UTC)": ("Opus", 12.5),
            "Current session (5h): 3% used · resets 11:30pm (UTC)": (None, 3),
        }.items():
            with self.subTest(line=line):
                limits, unparsed = cu.parse_usage(line, NOW)
                self.assertEqual(unparsed, [])
                self.assertEqual((limits[0]["scope"], limits[0]["percent"]), want)
                self.assertIsNotNone(limits[0]["resets_at"])

    def test_meaning_changes_are_unparsed(self) -> None:
        for line in [
            "Current week (Opus (new)): 5% used",  # A scope this parser cannot read is not "all models".
            "Current week: 3 of 5 days, 57% used",  # A number before the percent.
            "Current month (all models): 5% used",  # An unknown period.
            "Usage credits: 12% used · $6.00 / $50.00",
        ]:
            with self.subTest(line=line):
                self.assertEqual(cu.parse_usage(line, NOW), ([], [line]))

    def test_crlf(self) -> None:
        limits, _ = cu.parse_usage("Current week (all models): 5% used · resets 8pm (UTC)\r\n", NOW)
        self.assertEqual(len(limits), 1)


class ConfigTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def write(self, content: Any) -> Path:
        path = Path(self.dir.name) / "config.json"
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
        return path

    def limit(self, kind: str, scope: str | None = None) -> dict:
        return {"kind": kind, "scope": scope, "label": f"{kind}/{scope}"}

    def test_built_in(self) -> None:
        config = cu.load_config(None)
        self.assertEqual(cu.thresholds_for(self.limit("weekly_all"), config), {"warning": 75, "critical": 90})

    def test_cascade(self) -> None:
        config = cu.load_config(
            self.write(
                {
                    "_comment": "comments are keys that start with an underscore",
                    "default": {"warning": 70},
                    "kinds": {"session": {"critical": 95}, "weekly_scoped": {"warning": 65}},
                    "scopes": {"Opus": {"warning": 50, "critical": 80}},
                }
            )
        )
        self.assertEqual(cu.thresholds_for(self.limit("weekly_all"), config), {"warning": 70, "critical": 90})
        self.assertEqual(cu.thresholds_for(self.limit("session"), config), {"warning": 70, "critical": 95})
        self.assertEqual(
            cu.thresholds_for(self.limit("weekly_scoped", "Fable"), config), {"warning": 65, "critical": 90}
        )
        self.assertEqual(
            cu.thresholds_for(self.limit("weekly_scoped", "Opus"), config), {"warning": 50, "critical": 80}
        )

    def test_errors(self) -> None:
        bad = {
            "not json": "{",
            "top level": [],
            "unknown key": {"defaults": {}},
            "unknown level key": {"default": {"warn": 50}},
            "range": {"default": {"warning": 101}},
            "bool": {"default": {"warning": True}},
            "string": {"default": {"warning": "70"}},
            "order": {"default": {"warning": 95}},
            "kind order": {"kinds": {"session": {"critical": 50}}},
            "scope order": {"kinds": {"weekly_scoped": {"warning": 85}}, "scopes": {"Opus": {"critical": 80}}},
            "kinds type": {"kinds": []},
        }
        for name, content in bad.items():
            with self.subTest(name=name), self.assertRaises(cu.UsageError) as e:
                cu.load_config(self.write(content))
            self.assertEqual(e.exception.code, "config_error")

    def test_missing_explicit_file(self) -> None:
        with self.assertRaises(cu.UsageError) as e:
            cu.load_config(Path(self.dir.name) / "nope.json")
        self.assertEqual(e.exception.code, "config_error")

    def test_config_path(self) -> None:
        explicit = Path(self.dir.name) / "explicit.json"
        with mock.patch.dict(os.environ, {"CLAUDE_USAGE_CONFIG": str(explicit)}):
            self.assertEqual(cu.config_path(), explicit)  # Even before it exists: load_config reports it.
        xdg = Path(self.dir.name) / "xdg"
        env = {"XDG_CONFIG_HOME": str(xdg)}
        with mock.patch.dict(os.environ, env), mock.patch.dict(os.environ, {"CLAUDE_USAGE_CONFIG": ""}):
            self.assertIsNone(cu.config_path())
            (xdg / "claude-usage").mkdir(parents=True)
            (xdg / "claude-usage" / "config.json").write_text("{}", encoding="utf-8")
            self.assertEqual(cu.config_path(), xdg / "claude-usage" / "config.json")


class GradeTest(unittest.TestCase):
    def test_boundaries(self) -> None:
        th = {"warning": 75.0, "critical": 90.0}
        for percent, want in [
            (0, "normal"),
            (74.9, "normal"),
            (75, "warning"),
            (89, "warning"),
            (90, "critical"),
            (100, "critical"),
        ]:
            with self.subTest(percent=percent):
                self.assertEqual(cu.grade(percent, th), want)


class NormalizeTest(unittest.TestCase):
    def test_document(self) -> None:
        doc = cu.normalize(USAGE_TEXT, "2.1.330", NOW, None, cu.load_config(None))
        self.assertEqual(list(doc), ["schema", "as_of", "status", "limits", "unparsed", "grading", "source"])
        self.assertEqual(doc["schema"], "claude-usage/v2")
        self.assertEqual(doc["as_of"], "2026-12-14T21:00:00Z")
        self.assertEqual([lim["severity"] for lim in doc["limits"]], ["normal", "normal", "warning", "critical"])
        self.assertEqual(doc["status"], "critical")
        self.assertEqual(doc["limits"][0]["thresholds"], {"warning": 75, "critical": 90})
        self.assertEqual(doc["grading"], {"source": "built-in", "config_file": None})
        self.assertEqual(doc["source"], {"command": "claude -p /usage", "claude_version": "2.1.330"})

    def test_status_unknown_when_unparsed(self) -> None:
        doc = cu.normalize(
            "Current week (all models): 5% used\nSomething: 1% used\n", None, NOW, None, cu.load_config(None)
        )
        self.assertEqual(doc["status"], "unknown")

    def test_status_normal_when_empty(self) -> None:
        self.assertEqual(cu.normalize("", None, NOW, None, cu.load_config(None))["status"], "normal")


class FetchTest(unittest.TestCase):
    def fake(self, response: Any, returncode: int = 0) -> Any:
        calls = []

        def run(args: list[str]) -> subprocess.CompletedProcess:
            calls.append(args)
            if args == ["--version"]:
                return subprocess.CompletedProcess(args, 0, "2.1.330 (Claude Code)\n", "")
            out = response if isinstance(response, str) else json.dumps(response)
            return subprocess.CompletedProcess(args, returncode, out, "")

        self.calls = calls
        return mock.patch.object(cu, "run_claude", run)

    def test_success_and_arguments(self) -> None:
        with self.fake({"local_command": "usage", "total_cost_usd": 0, "is_error": False, "result": "hello"}):
            self.assertEqual(cu.fetch_usage_text(), ("hello", "2.1.330"))
        args = self.calls[1]
        self.assertEqual(args[:2], ["-p", "/usage"])
        self.assertIn("--no-session-persistence", args)
        self.assertEqual(args[args.index("--model") + 1], cu.NO_INFERENCE_MODEL)

    def test_errors(self) -> None:
        cases = {
            "not local": (
                {"local_command": None, "total_cost_usd": 0.2, "is_error": False, "result": "hi"},
                0,
                "not_local_command",
            ),
            "cost": (
                {"local_command": "usage", "total_cost_usd": 0.01, "is_error": False, "result": "hi"},
                0,
                "not_local_command",
            ),
            "is_error": (
                {"local_command": "usage", "total_cost_usd": 0, "is_error": True, "result": "no auth"},
                0,
                "claude_failed",
            ),
            "exit code": (
                {"local_command": "usage", "total_cost_usd": 0, "is_error": False, "result": "x"},
                1,
                "claude_failed",
            ),
            "not json": ("Error: not logged in", 1, "claude_failed"),
            "not object": ([1, 2], 0, "bad_response"),
            "no text": (
                {"local_command": "usage", "total_cost_usd": 0, "is_error": False, "result": None},
                0,
                "bad_response",
            ),
        }
        for name, (response, code, want) in cases.items():
            with self.subTest(name=name), self.fake(response, code), self.assertRaises(cu.UsageError) as e:
                cu.fetch_usage_text()
            self.assertEqual(e.exception.code, want)


class MainTest(unittest.TestCase):
    def run_main(self, argv: list[str], fetch: Any = None) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        fetch = fetch or (lambda: (USAGE_TEXT, "2.1.330"))
        with redirect_stdout(out), redirect_stderr(err), mock.patch.object(cu, "config_path", lambda: None):
            code = cu.main(argv, fetch=fetch, now=lambda: NOW)
        return code, out.getvalue(), err.getvalue()

    def test_json(self) -> None:
        code, out, _ = self.run_main(["--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["status"], "critical")

    def test_text(self) -> None:
        code, out, _ = self.run_main([])
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertTrue(lines[0].startswith("Current session"))
        self.assertIn("resets in 2h 30m (2026-12-14T23:30:00Z)", lines[0])
        self.assertRegex(lines[2], r"^Current week \(Opus\) +78% +warning +resets in ")
        self.assertEqual(lines[4], "unparsed  Usage credits: 12% used · $6.00 / $50.00")
        # The unparsed line does not widen the columns.
        self.assertRegex(lines[0], r"^Current session {13}23% {4}normal ")

    def test_raw(self) -> None:
        code, out, _ = self.run_main(["--raw"])
        self.assertEqual((code, out), (0, USAGE_TEXT + "\n"))

    def test_error_json(self) -> None:
        def fail() -> tuple[str, str | None]:
            raise cu.UsageError("claude_failed", "boom")

        code, out, err = self.run_main(["--json"], fail)
        self.assertEqual(code, 1)
        self.assertEqual(
            json.loads(out), {"schema": "claude-usage/v2", "error": {"code": "claude_failed", "message": "boom"}}
        )
        self.assertIn("boom", err)
        code, out, _ = self.run_main([], fail)
        self.assertEqual((code, out), (1, ""))

    def test_bad_config_fails_before_claude(self) -> None:
        def must_not_run() -> tuple[str, str | None]:
            raise AssertionError("fetch ran despite a bad config")

        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "config.json"
            path.write_text('{"default": {"warning": 95}}', encoding="utf-8")
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err), mock.patch.object(cu, "config_path", lambda: path):
                code = cu.main(["--json"], fetch=must_not_run, now=lambda: NOW)
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out.getvalue())["error"]["code"], "config_error")

    def test_flags(self) -> None:
        self.assertEqual(self.run_main(["--bogus"])[0], 2)
        self.assertEqual(self.run_main(["--json", "--raw"])[0], 2)
        code, out, _ = self.run_main(["--help"])
        self.assertEqual(code, 0)
        self.assertIn("Usage: claude-usage", out)


if __name__ == "__main__":
    unittest.main()
