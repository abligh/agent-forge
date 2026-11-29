"""A fake host for the untimed tests: systemctl --user and docker, as a
`run`, with nothing real frozen, stopped or started."""

from agent_forge import untimed
from tests.helpers import done


class FakeHost:

    def __init__(self, slice_=untimed.DEFAULT_SLICE):
        self.slice = slice_
        self.units = {}
        self.boxes = []
        self.calls = []
        self.manager = "running"
        self.timers = set()
        self.docker = True

    def scope(self, agent, mode, label="make", n=1, slice_=None,
              freezer="running"):
        unit = "forge-untimed-%s-%s-%d.scope" % (agent, label, n)
        self.units[unit] = {
            "Description": untimed.description(mode, agent, label),
            "Slice": slice_ or self.slice, "ActiveState": "active",
            "FreezerState": freezer}
        return unit

    def box(self, cid, unit, state="running"):
        self.boxes.append([cid, unit, state])

    def verbs(self, *names):
        """The calls whose verb is one of `names`, as (verb, target...)."""
        return [c for c in self.calls if c[0] in names]

    def __call__(self, args, cwd=None, env=None, timeout=None):
        args = list(args)
        if args[:1] == ["env"]:
            args = args[2:]
        if args[:2] == ["systemctl", "--user"]:
            return self.systemctl(args[2:])
        if args[:1] == ["docker"]:
            if not self.docker:
                return done(args, 127, "", "no docker")
            return self.dock(args[1:])
        if args[:2] == ["systemd-run", "--user"]:
            unit = [a for a in args if a.startswith("--unit=")][0][7:]
            self.calls.append(("timer", unit, args))
            if unit in self.timers:
                return done(args, 1, "", "Unit %s.timer already exists." % unit)
            self.timers.add(unit)
            return done(args, 0)
        raise AssertionError("unexpected command %r" % args)

    def systemctl(self, args):
        verb = args[0]
        if verb == "is-system-running":
            return done(args, 0 if self.manager == "running" else 1,
                        self.manager + "\n")
        if verb == "list-units":
            lines = ["%s loaded %s running %s" % (u, v["ActiveState"],
                                                 v["Description"])
                     for u, v in sorted(self.units.items())]
            return done(args, 0, "\n".join(lines) + "\n" if lines else "")
        if verb == "show":
            names = [a for a in args[1:] if a.endswith(".scope")]
            blocks = []
            for name in names:
                unit = self.units.get(name)
                if unit is None:
                    blocks.append("Id=%s\nActiveState=inactive\n" % name)
                    continue
                blocks.append("Id=%s\n" % name + "".join(
                    "%s=%s\n" % kv for kv in unit.items()))
            return done(args, 0, "\n".join(blocks))
        unit = args[1]
        self.calls.append((verb, unit))
        if unit not in self.units:
            return done(args, 1, "", "Unit %s not loaded." % unit)
        if verb == "freeze":
            self.units[unit]["FreezerState"] = "frozen"
        elif verb == "thaw":
            self.units[unit]["FreezerState"] = "running"
        elif verb == "stop":
            del self.units[unit]
        return done(args, 0)

    def dock(self, args):
        verb = args[0]
        if verb == "ps":
            return done(args, 0, "".join("\t".join(b) + "\n"
                                         for b in self.boxes))
        ids = [a for a in args[1:] if not a.startswith("-") and a != "10"]
        for cid in ids:
            self.calls.append(("docker-" + verb, cid))
            for b in self.boxes:
                if b[0] == cid:
                    b[2] = {"pause": "paused", "unpause": "running"}.get(
                        verb, "exited")
        self.boxes = [b for b in self.boxes if b[2] != "exited"]
        return done(args, 0)
