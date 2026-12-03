"""Tests for bin/forge-api-calls (#736)."""
import datetime
import tempfile
import unittest

from agent_forge import calls
from tests.helpers import load_tool

summary_tool = load_tool("forge-api-calls")
T0 = datetime.datetime(2026, 12, 3, 15, 0, 0, tzinfo=datetime.timezone.utc)


class Summary(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = self._tmp.name

    def test_the_summary_counts_by_tool(self):
        for minute, tool, path in ((1, "forge-pr-check", "/a"),
                                   (2, "forge-pr-check", "/a"),
                                   (3, "forge-pr-check", "/b"),
                                   (4, "forge-merger", "/a")):
            calls.note("rest", "GET", path, environ={
                calls.LOG_DIR_ENV: self.dir, calls.TOOL_ENV: tool},
                now=T0 + datetime.timedelta(minutes=minute))
        out = []
        summary_tool.main(["--logdir", self.dir, "--minutes", "10"], {},
                          out.append, now=T0 + datetime.timedelta(minutes=5))
        self.assertEqual(out, [
            "4 calls in the last 10 minutes (0.4 a minute)", "",
            "     3  forge-pr-check", "     2    rest GET /a",
            "     1    rest GET /b", "", "     1  forge-merger",
            "     1    rest GET /a"])


    def test_calls_before_the_window_are_left_out(self):
        calls.note("rest", "GET", "/old", environ={
            calls.LOG_DIR_ENV: self.dir, calls.TOOL_ENV: "forge-router"},
            now=T0)
        out = []
        summary_tool.main(["--logdir", self.dir, "--minutes", "5"], {},
                          out.append, now=T0 + datetime.timedelta(minutes=30))
        self.assertEqual(out, ["0 calls in the last 5 minutes (0.0 a minute)"])


if __name__ == "__main__":
    unittest.main()
