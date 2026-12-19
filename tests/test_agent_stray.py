#!/usr/bin/env python3
"""One agent only (plugin/moonraker/components/obico_agent.py).

- agent_pids() finds this user's moonraker-obico processes of one config
  and no others.
- An agent started with _die_with_parent stops when the process that
  started it is killed outright (SIGKILL: no close(), as when
  S62moonraker kills a Moonraker that didn't stop in time).

Linux only (/proc, prctl). Run: python3 tests/test_agent_stray.py
"""
import importlib.util
import os
import signal
import subprocess
import sys
import tempfile
import time
import types
import unittest

TOP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMPONENT = os.path.join(TOP, "plugin", "moonraker", "components",
                         "obico_agent.py")


def load_component():
    """The component without Moonraker: a stand-in for ..common."""
    pkg = types.ModuleType("mr")
    pkg.__path__ = []
    comps = types.ModuleType("mr.components")
    comps.__path__ = []
    common = types.ModuleType("mr.common")
    common.RequestType = type("RequestType", (), {"GET": 1, "POST": 2})
    sys.modules.update({"mr": pkg, "mr.components": comps,
                        "mr.common": common})
    spec = importlib.util.spec_from_file_location(
        "mr.components.obico_agent", COMPONENT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


agent = load_component()
SLEEPER = "import time; time.sleep(60)"


def fake_agent(cfg):
    """A process whose argv looks like the agent's for cfg."""
    return subprocess.Popen([sys.executable, "-c", SLEEPER, "-m",
                             "moonraker_obico.app", "-c", cfg])


def gone(pid, timeout=5.):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            with open("/proc/%d/stat" % pid) as f:
                if f.read().split(") ")[-1].startswith("Z"):
                    return True
        except OSError:
            return True
        time.sleep(.05)
    return False


class Strays(unittest.TestCase):
    def test_agent_pids_matches_the_config(self):
        with tempfile.TemporaryDirectory() as d:
            mine = os.path.join(d, "moonraker-obico.cfg")
            other = os.path.join(d, "other.cfg")
            a, b = fake_agent(mine), fake_agent(other)
            try:
                time.sleep(.3)
                self.assertEqual(agent.agent_pids(mine), [a.pid])
                self.assertEqual(agent.agent_pids(mine, skip=a.pid), [])
                self.assertEqual(agent.agent_pids(other), [b.pid])
            finally:
                for p in (a, b):
                    p.kill()
                    p.wait()

    def test_agent_stops_when_its_parent_is_killed(self):
        # A parent (Moonraker's stand-in) starts the agent the way the
        # component does, prints its pid and waits; then it is SIGKILLed
        parent_code = (
            "import importlib.util, os, subprocess, sys, time, types\n"
            "sys.path.insert(0, %r)\n"
            "from test_agent_stray import agent\n"
            "p = subprocess.Popen([sys.executable, '-c', %r],"
            " start_new_session=True, preexec_fn=agent._die_with_parent)\n"
            "print(p.pid, flush=True)\n"
            "time.sleep(60)\n" % (os.path.dirname(__file__), SLEEPER))
        parent = subprocess.Popen([sys.executable, "-c", parent_code],
                                  stdout=subprocess.PIPE, text=True)
        child = int(parent.stdout.readline())
        try:
            time.sleep(.3)
            self.assertFalse(gone(child, .2), "agent didn't start")
            parent.send_signal(signal.SIGKILL)
            parent.wait()
            self.assertTrue(gone(child), "agent outlived its parent")
        finally:
            try:
                os.kill(child, signal.SIGKILL)
            except OSError:
                pass


if __name__ == "__main__":
    unittest.main()
