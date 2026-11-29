"""Tests for agent_forge/untimed.py: finding forge-untimed's scopes, and
what a hold and a thaw do to them, against a fake systemd and docker."""

import datetime
import json
import os
import tempfile
import unittest

from agent_forge import untimed
from tests.fake_untimed import FakeHost

T0 = datetime.datetime(2026, 10, 20, 9, 0, tzinfo=datetime.timezone.utc)
ENV = {"XDG_RUNTIME_DIR": "/run/user/1000"}


class Names(unittest.TestCase):

    def test_settings_default_off(self):
        self.assertEqual(untimed.settings({}), {
            "enabled": False, "default_on_hold": "freeze",
            "slice": "forge-untimed.slice"})
        self.assertTrue(untimed.settings(
            {"untimed": {"enabled": True}})["enabled"])

    def test_unit_parts_are_safe(self):
        self.assertEqual(untimed.unit_part("make gate/x"), "make_gate_x")
        self.assertEqual(untimed.unit_part("gate-20261021T081500Z-3fa2"),
                         "gate-20261021T081500Z-3fa2")
        self.assertEqual(untimed.unit_part("///"), "x")
        self.assertEqual(len(untimed.unit_part("a" * 99)), untimed.PART_MAX)

    def test_description_round_trips(self):
        text = untimed.description("stop", "Carol", "a  long\nlabel")
        self.assertEqual(untimed.parse_description(text),
                         ("stop", "Carol", "a long label"))
        self.assertIsNone(untimed.parse_description("forge-untimed mode=x "
                                                    "agent=A label=b"))
        self.assertIsNone(untimed.parse_description("something else"))

    def test_bus_env(self):
        self.assertEqual(untimed.bus_env(ENV), [])
        self.assertEqual(untimed.bus_env({}, uid=7, isdir=lambda p: True),
                         ["env", "XDG_RUNTIME_DIR=/run/user/7"])
        self.assertEqual(untimed.bus_env({}, uid=7, isdir=lambda p: False),
                         [])

    def test_runtime_dir(self):
        self.assertEqual(untimed.runtime_dir(ENV),
                         "/run/user/1000/forge-untimed")
        self.assertEqual(untimed.runtime_dir({}, uid=5),
                         "/run/user/5/forge-untimed")


class Scopes(unittest.TestCase):

    def setUp(self):
        self.host = FakeHost()
        self.lines = []

    def test_only_the_slice_is_ours(self):
        a = self.host.scope("Ann", "freeze")
        b = self.host.scope("Bob", "freeze", slice_="other.slice")
        ours, every = untimed.scopes(self.host, ENV, untimed.DEFAULT_SLICE)
        self.assertEqual([s["unit"] for s in ours], [a])
        self.assertEqual(every, {a, b})

    def test_a_failing_systemctl_finds_nothing(self):
        def run(args, **_):
            from tests.helpers import done
            return done(args, 1, "", "Failed to connect to bus")
        self.assertEqual(untimed.scopes(run, ENV, "x.slice"), ([], set()))

    def test_hold_freezes_stops_and_waits_by_mode_skipping_the_holder(self):
        fr = self.host.scope("Ann", "freeze")
        st = self.host.scope("Bob", "stop")
        fi = self.host.scope("Cat", "finish")
        own = self.host.scope("Holder", "freeze")
        self.host.box("c1", fr)
        self.host.box("c2", st)
        self.host.box("c3", own)
        finish = untimed.hold(self.host, ENV, untimed.DEFAULT_SLICE,
                              "Holder", self.lines.append)
        self.assertEqual(finish, [fi])
        self.assertEqual(self.host.units[fr]["FreezerState"], "frozen")
        self.assertNotIn(st, self.host.units)
        self.assertEqual(self.host.units[own]["FreezerState"], "running")
        self.assertEqual(self.host.units[fi]["FreezerState"], "running")
        self.assertIn(("docker-pause", "c1"), self.host.calls)
        self.assertIn(("docker-stop", "c2"), self.host.calls)
        self.assertNotIn(("docker-pause", "c3"), self.host.calls)
        self.assertEqual(untimed.frozen(self.host, ENV,
                                        untimed.DEFAULT_SLICE), [fr])

    def test_pending_waits_for_the_scope_and_its_containers(self):
        fi = self.host.scope("Cat", "finish")
        self.host.box("c9", fi)
        self.assertEqual(untimed.pending(self.host, ENV, [fi]), [fi])
        del self.host.units[fi]
        self.assertEqual(untimed.pending(self.host, ENV, [fi]), [fi])
        self.host.boxes = []
        self.assertEqual(untimed.pending(self.host, ENV, [fi]), [])

    def test_thaw_thaws_frozen_scopes_and_their_containers(self):
        fr = self.host.scope("Ann", "freeze", freezer="frozen")
        elsewhere = self.host.scope("Bob", "freeze", slice_="o.slice",
                                    freezer="frozen")
        self.host.box("c1", fr, "paused")
        self.host.box("c2", elsewhere, "paused")
        self.host.box("c3", "forge-untimed-Gone-x-1.scope", "paused")
        self.host.box("c4", "not-ours", "paused")
        n = untimed.thaw(self.host, ENV, untimed.DEFAULT_SLICE,
                         self.lines.append)
        self.assertEqual(n, 3)
        self.assertEqual(self.host.units[fr]["FreezerState"], "running")
        self.assertEqual(self.host.units[elsewhere]["FreezerState"],
                         "frozen")
        unpaused = [c[1] for c in self.host.verbs("docker-unpause")]
        self.assertEqual(sorted(unpaused), ["c1", "c3"])

    def test_no_docker_is_fine(self):
        self.host.docker = False
        fr = self.host.scope("Ann", "freeze")
        untimed.hold(self.host, ENV, untimed.DEFAULT_SLICE, "H",
                     self.lines.append)
        self.assertEqual(self.host.units[fr]["FreezerState"], "frozen")
        untimed.thaw(self.host, ENV, untimed.DEFAULT_SLICE,
                     self.lines.append)
        self.assertEqual(self.host.units[fr]["FreezerState"], "running")

    def test_a_failure_is_said(self):
        fr = self.host.scope("Ann", "freeze")

        def run(args, **kw):
            if "freeze" in args:
                from tests.helpers import done
                return done(args, 1, "", "Unit cannot be frozen")
            return self.host(args, **kw)
        untimed.hold(run, ENV, untimed.DEFAULT_SLICE, "H", self.lines.append)
        self.assertIn("untimed: freezing %s failed: Unit cannot be frozen"
                      % fr, self.lines)


class Records(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.join(tmp.name, "forge-untimed")

    def test_numbers_are_the_lowest_free(self):
        a = untimed.new_record(self.dir, "Ann", "make", "freeze", 1, T0)
        b = untimed.new_record(self.dir, "Ann", "make", "freeze", 2, T0)
        self.assertEqual(a, "forge-untimed-Ann-make-1.scope")
        self.assertEqual(b, "forge-untimed-Ann-make-2.scope")
        untimed.update_record(self.dir, a, state="ended", exit=0,
                              ended=untimed.stamp(T0))
        with open(os.path.join(self.dir, a + ".json")) as f:
            self.assertEqual(json.load(f)["state"], "ended")

    def test_old_ended_records_are_pruned(self):
        a = untimed.new_record(self.dir, "Ann", "make", "freeze", 1, T0)
        b = untimed.new_record(self.dir, "Ann", "make", "freeze", 2, T0)
        untimed.update_record(self.dir, a, state="ended",
                              ended=untimed.stamp(T0))
        later = T0 + datetime.timedelta(days=2)
        found = untimed.records(self.dir, later, is_alive=lambda pid: True)
        self.assertEqual([r["scope"] for r in found], [b])
        self.assertEqual(untimed.records(self.dir, later,
                                         is_alive=lambda pid: False), [])
        self.assertEqual(os.listdir(self.dir), [])

    def test_no_folder_no_records(self):
        self.assertEqual(untimed.records(self.dir, T0), [])


if __name__ == "__main__":
    unittest.main()
