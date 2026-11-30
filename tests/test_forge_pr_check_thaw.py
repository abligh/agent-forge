"""Tests for designs/0020's safety net in the build check: with
quiet.untimed.enabled, each queueing tick thaws untimed work once no
quiet hold is live (`main` calling it: test_forge_pr_check.Main)."""

import datetime
import os
from unittest import mock

from agent_forge import config, quiet
from tests.fake_untimed import FakeHost
from tests.helpers import example
from tests.test_forge_pr_check import T0, StateCase, pc

ON = {"untimed": {"enabled": True}}


class ThawUntimed(StateCase):

    def setUp(self):
        super().setUp()
        self.folder = os.path.join(self._tmp.name, "quiet")
        os.makedirs(self.folder)
        patched = mock.patch.object(pc, "QUIET_DIR", self.folder)
        patched.start()
        self.addCleanup(patched.stop)
        self.host = FakeHost()
        self.unit = self.host.scope("Alice", "freeze", freezer="frozen")

    def thaw(self, section=ON, when=T0):
        return pc.thaw_untimed(section, {"XDG_RUNTIME_DIR": "/run/user/1"},
                               when, self.host, self.lines.append)

    def test_no_hold_live_thaws(self):
        self.assertEqual(self.thaw(), 1)
        self.assertEqual(self.host.verbs("thaw"), [("thaw", self.unit)])
        self.assertEqual(self.lines,
                         ["untimed: thawed %s (Alice)" % self.unit])

    def test_a_live_hold_thaws_nothing(self):
        quiet.hold(self.folder, "Bob", 30, "timing run",
                   T0 - datetime.timedelta(minutes=1))
        self.assertEqual(self.thaw(), 0)
        self.assertEqual(self.host.calls, [])

    def test_an_expired_hold_thaws(self):
        quiet.hold(self.folder, "Bob", 30, "timing run",
                   T0 - datetime.timedelta(hours=1))
        self.assertEqual(self.thaw(), 1)

    def test_off_unless_enabled(self):
        for section in ({}, {"untimed": {"enabled": False}}):
            self.assertEqual(self.thaw(section), 0)
        self.assertEqual(self.host.calls, [])

    def test_nothing_without_a_quiet_directory(self):
        with mock.patch.object(pc, "QUIET_DIR", None):
            self.assertEqual(self.thaw(), 0)
        self.assertEqual(self.host.calls, [])

    def test_nothing_frozen_says_nothing(self):
        self.host.units[self.unit]["FreezerState"] = "running"
        self.assertEqual(self.thaw(), 0)
        self.assertEqual(self.lines, [])

    def test_a_host_without_systemctl_thaws_nothing(self):
        def missing(args, **kw):
            raise FileNotFoundError(args[0])
        self.assertEqual(pc.thaw_untimed(ON, {}, T0, missing,
                                         self.lines.append), 0)


def tearDownModule():
    pc.configure(config.Project(example(), None))
