"""Tests for agent_forge/calls.py and bin/forge-api-calls (#736)."""
import datetime
import os
import tempfile
import unittest

from agent_forge import calls, github
T0 = datetime.datetime(2026, 12, 3, 15, 0, 0, tzinfo=datetime.timezone.utc)


class Templates(unittest.TestCase):

    def test_numbers_and_shas_become_placeholders_and_the_query_goes(self):
        self.assertEqual(
            calls.template("repos/o/r/commits/%s/status?per_page=100"
                           % ("ab" * 20)), "/repos/o/r/commits/SHA/status")
        self.assertEqual(calls.template(
            "https://api.github.com/repos/o/r/pulls/12/reviews"),
            "/repos/o/r/pulls/N/reviews")

    def test_gh_arguments(self):
        self.assertEqual(calls.from_gh(["api", "--paginate", "repos/o/r/pulls"]),
                         ("rest", "GET", "/repos/o/r/pulls", True))
        self.assertEqual(calls.from_gh(
            ["api", "-X", "DELETE", "repos/o/r/issues/4/labels/x"]),
            ("rest", "DELETE", "/repos/o/r/issues/N/labels/x", False))
        # gh's own rule: fields and no -X make a POST.
        self.assertEqual(calls.from_gh(
            ["api", "repos/o/r/issues/4/comments", "-f", "body=hi"]),
            ("rest", "POST", "/repos/o/r/issues/N/comments", False))
        self.assertEqual(calls.from_gh(
            ["api", "--jq", ".x", "graphql", "-f", "query=q"]),
            ("graphql", "POST", "/graphql", False))
        self.assertEqual(calls.from_gh(["pr", "view", "4"]),
                         ("gh", "-", "pr view", False))

    def test_no_field_value_is_written(self):
        # A body or token must never reach the file.
        kind, method, path, _ = calls.from_gh(
            ["api", "repos/o/r/issues/4/comments", "-f", "body=secret words"])
        self.assertNotIn("secret", " ".join([kind, method, path]))


class Tally(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = self._tmp.name
        self.env = {calls.LOG_DIR_ENV: self.dir, calls.TOOL_ENV: "forge-merger"}

    def test_nothing_is_written_without_the_directory(self):
        calls.note("rest", "GET", "/x", environ={}, now=T0)
        self.assertEqual(os.listdir(self.dir), [])

    def test_lines_go_to_the_days_file_and_read_back(self):
        calls.note("rest", "GET", "/repos/o/r/pulls", True, self.env, T0)
        calls.note("graphql", "POST", "/graphql", environ=self.env,
                   now=T0 + datetime.timedelta(minutes=5))
        self.assertEqual(os.listdir(self.dir), ["api-calls-2026-12-03.log"])
        rows = list(calls.read(self.dir, T0 + datetime.timedelta(minutes=1),
                               today=T0.date()))
        self.assertEqual(rows, [(T0 + datetime.timedelta(minutes=5),
                                 "forge-merger", "graphql", "POST",
                                 "/graphql", False)])

    def test_an_unwritable_directory_is_no_error(self):
        calls.note("rest", "GET", "/x", environ={
            calls.LOG_DIR_ENV: os.path.join(self.dir, "missing")}, now=T0)

    def test_old_days_are_pruned(self):
        for day in ("2026-11-20", "2026-11-26", "2026-12-03"):
            open(os.path.join(self.dir, "api-calls-%s.log" % day), "w").close()
        open(os.path.join(self.dir, "forge-merger.log"), "w").close()
        calls.prune(self.dir, today=T0.date())
        self.assertEqual(sorted(os.listdir(self.dir)), [
            "api-calls-2026-11-26.log", "api-calls-2026-12-03.log",
            "forge-merger.log"])

    def test_api_call_notes_each_request(self):
        old = os.environ.get(calls.LOG_DIR_ENV), os.environ.get(calls.TOOL_ENV)
        os.environ.update(self.env)
        try:
            # Nothing listens there: the request fails, and is still noted.
            github.api_call("http://127.0.0.1:9/repos/o/r/pulls/3", None)
            github.api_call("http://127.0.0.1:9/graphql", None, method="POST")
        finally:
            for key, value in zip((calls.LOG_DIR_ENV, calls.TOOL_ENV), old):
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
        rows = [r[1:] for r in calls.read(
            self.dir, datetime.datetime.now(datetime.timezone.utc)
            - datetime.timedelta(minutes=5))]
        self.assertEqual(rows, [
            ("forge-merger", "rest", "GET", "/repos/o/r/pulls/N", False),
            ("forge-merger", "graphql", "POST", "/graphql", False)])


if __name__ == "__main__":
    unittest.main()
