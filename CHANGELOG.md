# Changelog

## v1.0.0

First release: Obico for Kiln OS.

- moonraker-obico 2.2.8 runs under Moonraker: started once the printer is
  linked, restarted if it exits, stopped with Moonraker. No root, no init
  script.
- Linking by code: `OBICO_LINK CODE=123456 [SERVER=http://host:3334]`,
  `OBICO_STATUS`, `OBICO_UNLINK`; the same under `/server/obico/`.
- Obico's macros (`OBICO_LINK_STATUS`, `_OBICO_LAYER_CHANGE`, `_OBICO_RELINK`)
  come with the plugin; nothing is added to `printer.cfg`.
- Webcam snapshots (no live video: Janus and ffmpeg aren't on Kiln OS); the
  AI failure detection works on the snapshots.
- On a 256 MiB printer the agent is the first process the kernel stops when
  memory runs out, so Klipper keeps running. The agent uses about 15-18 MB.
- Left out: printer discovery (Flask, netaddr) and crash reports to Obico
  (sentry-sdk; a no-op stand-in instead).
