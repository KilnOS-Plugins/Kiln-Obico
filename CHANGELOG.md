# Changelog

## v1.0.2

- **Runs on any printer.** On a printer other than the AD5X (the Creator 5),
  Kiln OS asks you to confirm a plugin that doesn't say which printers it
  is for, and remembers the confirmation against the plugin's files. The
  agent writes its own settings into the plugin folder when it starts, so
  at the next start the confirmation no longer matched and Kiln OS skipped
  the plugin. The plugin now says it runs on any printer (it drives no
  pins), so there is nothing to confirm. It needs Kiln OS with plugin API
  1.22 or later (Kiln OS 1.3).

## v1.0.1

- **One agent at a time.** When Moonraker didn't stop cleanly (Kiln OS
  restarts it at every plugin switch, and stops it hard after 10 s), its
  agent kept running, and the next Moonraker started another one. The
  Obico server then saw the printer's token twice and closed every
  connection ("Shared auth_token detected"), so the printer kept dropping
  off Obico. Now the agent stops when Moonraker exits, however it exits,
  and Moonraker stops any agent still running before it starts its own:
  updating to this version also cleans up agents left by v1.0.0.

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
