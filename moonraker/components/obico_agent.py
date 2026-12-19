# Run moonraker-obico under Moonraker on Kiln OS (plugin "obico")
#
# Kiln OS has no systemd and no package manager, so the plugin brings
# moonraker-obico and its libraries (agent/lib) and this component starts
# the agent as Moonraker's child process, restarts it when it exits, and
# stops it with Moonraker.
#
# The agent runs only once the printer is linked (an auth_token in
# printer_data/config/moonraker-obico.cfg): OBICO_LINK CODE=... (plugin.cfg)
# calls obico_link here, which asks the Obico server for the token and
# starts the agent. A printer that is not linked runs nothing.
#
# The agent is the first thing the kernel's out-of-memory killer takes
# (oom_score_adj 1000), so on a 256 MiB printer it goes before Klipper.
#
# Only one agent may run: the Obico server closes every connection of a
# token it sees twice ("Shared auth_token detected"). Moonraker doesn't
# always stop cleanly (S62moonraker kills it after 10 s), and then close()
# never runs. So the agent gets SIGTERM from the kernel when Moonraker
# exits however it exits (PR_SET_PDEATHSIG), and before starting one the
# component stops any agent of this config still running (one left by an
# older version of the plugin).
#
# Copyright (C) 2026 Hunter Laux <hunterlaux@gmail.com>
#
# This file may be distributed under the terms of the GNU GPLv3 license.

from __future__ import annotations

import asyncio
import configparser
import ctypes
import logging
import os
import pathlib
import re
import signal
import sys
import time
import urllib.parse
from typing import TYPE_CHECKING, Any, Dict, Optional

from ..common import RequestType

if TYPE_CHECKING:
    from ..confighelper import ConfigHelper
    from ..common import WebRequest

PLUGIN_DIR = pathlib.Path(__file__).resolve().parents[2]
AGENT_LIB = PLUGIN_DIR / "agent" / "lib"
CODE_RE = re.compile(r"^\s*\d{6}\s*$")
# Restart delays after the agent exits: 5 s, then longer while it keeps
# failing, back to 5 s once it ran for 10 minutes
RESTART_DELAYS = (5, 15, 60, 300)
RAN_LONG = 600.
# How long a stopping agent gets before SIGKILL: well inside the 10 s
# S62moonraker gives Moonraker itself
STOP_WAIT = 5.
PR_SET_PDEATHSIG = 1


def _die_with_parent() -> None:
    """In the agent, before exec: SIGTERM when Moonraker exits."""
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        libc.prctl(PR_SET_PDEATHSIG, signal.SIGTERM, 0, 0, 0)
    except Exception:
        pass
    # Moonraker may already be gone (between fork and prctl)
    if os.getppid() == 1:
        os._exit(1)


def agent_pids(cfg_path: str, skip: int = -1) -> list:
    """This user's moonraker-obico processes for this config."""
    uid = os.getuid()
    pids = []
    for name in os.listdir("/proc"):
        if not name.isdigit() or int(name) in (skip, os.getpid()):
            continue
        try:
            if os.stat(f"/proc/{name}").st_uid != uid:
                continue
            with open(f"/proc/{name}/cmdline", "rb") as f:
                argv = f.read().split(b"\0")
        except OSError:
            continue
        if b"moonraker_obico.app" in argv and cfg_path.encode() in argv:
            pids.append(int(name))
    return pids


class ObicoAgent:
    def __init__(self, config: ConfigHelper) -> None:
        self.server = config.get_server()
        self.default_server = config.get("server_url", "https://app.obico.io")
        data_path = pathlib.Path(self.server.get_app_args()["data_path"])
        self.cfg_path = data_path / "config" / "moonraker-obico.cfg"
        self.log_path = data_path / "logs" / "moonraker-obico.log"
        self.proc: Optional[asyncio.subprocess.Process] = None
        self.supervisor: Optional[asyncio.Task] = None
        self.wanted = False
        self.failures = 0
        self.started_at = 0.
        self.last_exit: Optional[int] = None
        self.server.register_remote_method("obico_link", self._remote_link)
        self.server.register_remote_method("obico_unlink", self._remote_unlink)
        self.server.register_remote_method("obico_status", self._remote_status)
        self.server.register_endpoint(
            "/server/obico/status", RequestType.GET, self._handle_status)
        self.server.register_endpoint(
            "/server/obico/link", RequestType.POST, self._handle_link)
        self.server.register_endpoint(
            "/server/obico/unlink", RequestType.POST, self._handle_unlink)

    async def component_init(self) -> None:
        self._write_default_cfg()
        if self._auth_token():
            self._start()

    # The agent's config file

    def _read_cfg(self) -> configparser.ConfigParser:
        cp = configparser.ConfigParser()
        cp.read(self.cfg_path)
        return cp

    def _write_cfg(self, cp: configparser.ConfigParser) -> None:
        tmp = self.cfg_path.with_suffix(".cfg.tmp")
        with open(tmp, "w") as f:
            cp.write(f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.cfg_path)

    def _write_default_cfg(self) -> None:
        if self.cfg_path.exists():
            return
        cp = configparser.ConfigParser()
        cp["server"] = {"url": self.default_server, "sentry_opt": "out"}
        cp["moonraker"] = {"host": "127.0.0.1", "port": "7125"}
        # Snapshots only: Janus (WebRTC streaming) isn't on Kiln OS
        cp["webcam"] = {"disable_video_streaming": "True"}
        cp["logging"] = {"path": str(self.log_path), "level": "INFO"}
        self._write_cfg(cp)

    def _auth_token(self) -> str:
        return self._read_cfg().get("server", "auth_token", fallback="")

    def _server_url(self) -> str:
        return self._read_cfg().get("server", "url", fallback=self.default_server)

    # The agent process

    def _start(self) -> None:
        self.wanted = True
        if self.supervisor is None or self.supervisor.done():
            self.supervisor = self.server.get_event_loop().create_task(
                self._supervise())

    async def _stop(self) -> None:
        self.wanted = False
        if self.supervisor is not None:
            self.supervisor.cancel()
            self.supervisor = None
        await self._kill()

    async def _kill(self) -> None:
        proc, self.proc = self.proc, None
        if proc is None or proc.returncode is not None:
            return
        proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), STOP_WAIT)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()

    async def _stop_strays(self) -> None:
        """Stop agents of this config that aren't ours (left running by a
        Moonraker that was killed before it could stop them)."""
        own = self.proc.pid if self.proc is not None else -1
        pids = agent_pids(str(self.cfg_path), own)
        if not pids:
            return
        logging.info(f"obico: stopping agents left running: {pids}")
        for sig in (signal.SIGTERM, signal.SIGKILL):
            for pid in pids:
                try:
                    os.kill(pid, sig)
                except OSError:
                    pass
            for _ in range(int(STOP_WAIT * 10)):
                pids = [p for p in pids if os.path.exists(f"/proc/{p}")]
                if not pids:
                    return
                await asyncio.sleep(.1)

    async def _supervise(self) -> None:
        while self.wanted:
            if not self._auth_token():
                # Unlinked behind our back (the server's relink request
                # removes the token, then asks systemd for a restart)
                logging.info("obico: no auth_token any more, agent stopped")
                self.wanted = False
                break
            env = dict(os.environ)
            env["PYTHONPATH"] = str(AGENT_LIB)
            env.pop("PYTHONHOME", None)
            await self._stop_strays()
            log = open(self.log_path, "ab")
            try:
                self.proc = await asyncio.create_subprocess_exec(
                    sys.executable, "-m", "moonraker_obico.app",
                    "-c", str(self.cfg_path), "-l", str(self.log_path),
                    # stdout repeats what the agent logs to the file; stderr
                    # has what comes before its logging (an import error)
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.DEVNULL, stderr=log,
                    env=env, cwd=str(PLUGIN_DIR), start_new_session=True,
                    preexec_fn=_die_with_parent)
            finally:
                log.close()
            self.started_at = time.monotonic()
            self._make_expendable(self.proc.pid)
            logging.info(f"obico: agent started, pid {self.proc.pid}")
            watch = asyncio.ensure_future(self._watch_token())
            try:
                self.last_exit = await self.proc.wait()
            finally:
                watch.cancel()
            ran = time.monotonic() - self.started_at
            self.proc = None
            if not self.wanted:
                break
            self.failures = 0 if ran >= RAN_LONG else self.failures + 1
            delay = RESTART_DELAYS[min(self.failures, len(RESTART_DELAYS) - 1)]
            logging.info(
                f"obico: agent exited ({self.last_exit}) after {ran:.0f} s, "
                f"restart in {delay} s")
            await asyncio.sleep(delay)

    async def _watch_token(self) -> None:
        while True:
            await asyncio.sleep(10.)
            if not self._auth_token():
                await self._kill()
                return

    def _make_expendable(self, pid: int) -> None:
        try:
            with open(f"/proc/{pid}/oom_score_adj", "w") as f:
                f.write("1000")
        except OSError:
            logging.exception("obico: oom_score_adj")

    async def close(self) -> None:
        await self._stop()

    # Linking

    async def _link(self, code: str, server: str = "") -> Dict[str, Any]:
        if not CODE_RE.match(str(code)):
            raise self.server.error("the code is the 6 digits the Obico app shows", 400)
        url = (server or self._server_url()).strip().rstrip("/")
        parts = urllib.parse.urlparse(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise self.server.error(f"not a server address: {url}", 400)
        client = self.server.lookup_component("http_client")
        verify = (f"{url}/api/v1/octo/verify/?"
                  + urllib.parse.urlencode({"code": str(code).strip()}))
        resp = await client.post(verify, body="", connect_timeout=10.,
                                 request_timeout=20., attempts=1)
        if resp.has_error():
            if resp.status_code in (400, 404):
                raise self.server.error(
                    "the server refused the code: it is wrong or expired, get a new one", 400)
            raise self.server.error(
                f"no answer from {url} ({resp.status_code or resp.error})", 502)
        try:
            token = resp.json()["printer"]["auth_token"]
        except Exception:
            raise self.server.error(f"{url} sent no auth_token", 502)
        await self._kill()
        cp = self._read_cfg()
        if not cp.has_section("server"):
            cp.add_section("server")
        cp.set("server", "url", url)
        cp.set("server", "auth_token", token)
        self._write_cfg(cp)
        self.failures = 0
        self._start()
        return {"linked": True, "server": url}

    async def _unlink(self) -> Dict[str, Any]:
        await self._stop()
        cp = self._read_cfg()
        if cp.has_option("server", "auth_token"):
            cp.remove_option("server", "auth_token")
            self._write_cfg(cp)
        return {"linked": False}

    def _status(self) -> Dict[str, Any]:
        running = self.proc is not None and self.proc.returncode is None
        return {
            "linked": bool(self._auth_token()),
            "server": self._server_url(),
            "running": running,
            "pid": self.proc.pid if running and self.proc else None,
            "uptime": round(time.monotonic() - self.started_at) if running else 0,
            "last_exit": self.last_exit,
            "config": str(self.cfg_path),
            "log": str(self.log_path),
        }

    # Klipper side (plugin.cfg macros)

    async def _respond(self, msg: str) -> None:
        kapi = self.server.lookup_component("klippy_apis")
        msg = msg.replace('"', "'").replace("\n", " ")
        try:
            await kapi.run_gcode(f'RESPOND PREFIX=obico MSG="{msg}"')
        except Exception:
            logging.exception("obico: respond")

    async def _remote_link(self, code: Any = "", server: str = "") -> None:
        try:
            r = await self._link(str(code), str(server or ""))
            await self._respond(f"linked to {r['server']}, agent starting")
        except Exception as e:
            await self._respond(f"link failed: {e}")

    async def _remote_unlink(self) -> None:
        await self._unlink()
        await self._respond("unlinked, agent stopped")

    async def _remote_status(self) -> None:
        s = self._status()
        if not s["linked"]:
            await self._respond(f"not linked (server {s['server']}); OBICO_LINK CODE=...")
        elif s["running"]:
            await self._respond(f"linked to {s['server']}, agent running for {s['uptime']} s")
        else:
            await self._respond(f"linked to {s['server']}, agent not running "
                                f"(last exit {s['last_exit']}), see {s['log']}")

    # HTTP API

    async def _handle_status(self, web_request: WebRequest) -> Dict[str, Any]:
        return self._status()

    async def _handle_link(self, web_request: WebRequest) -> Dict[str, Any]:
        return await self._link(web_request.get_str("code"),
                                web_request.get_str("server", ""))

    async def _handle_unlink(self, web_request: WebRequest) -> Dict[str, Any]:
        return await self._unlink()


def load_component(config: ConfigHelper) -> ObicoAgent:
    return ObicoAgent(config)
