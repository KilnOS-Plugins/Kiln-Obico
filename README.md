# obico

[Obico](https://www.obico.io) (formerly The Spaghetti Detective) for Kiln OS:
remote monitoring, webcam snapshots and AI failure detection, with the
Obico cloud or your own Obico server.

The plugin brings [moonraker-obico](https://github.com/TheSpaghettiDetective/moonraker-obico)
and the Python libraries it needs, and runs it under Moonraker: Moonraker
starts the agent once the printer is linked, restarts it if it exits and
stops it when Moonraker stops. Nothing runs until the printer is linked.

## Linking

1. In the Obico app (web or mobile), add a printer: Klipper, then the
   manual setup that shows a 6-digit code.
2. On the printer's console (Fluidd, Mainsail or the touch screen's
   console):

   ```
   OBICO_LINK CODE=123456
   ```

   For a self-hosted Obico server, give its address the first time:

   ```
   OBICO_LINK CODE=123456 SERVER=http://192.168.1.10:3334
   ```

The console answers `obico: linked to ...`. `OBICO_STATUS` shows whether
the agent runs, `OBICO_UNLINK` stops it and forgets the link.

The same over Moonraker's API: `GET /server/obico/status`,
`POST /server/obico/link?code=123456[&server=...]`,
`POST /server/obico/unlink`.

## Files

- `printer_data/config/moonraker-obico.cfg`: the agent's settings (made
  on the first start; the link writes the server address and the
  printer's token there). Edit it like any moonraker-obico config;
  `OBICO_UNLINK` then `OBICO_LINK` to restart the agent after a change.
- `printer_data/logs/moonraker-obico.log`: the agent's log.

## What differs from a normal moonraker-obico install

- **Snapshots, not live video.** Janus (WebRTC) and the ffmpeg streaming
  aren't on Kiln OS, so `disable_video_streaming = True`: the app shows
  snapshots, and the failure detection works on them as usual.
- **No printer discovery.** Linking is by code only; discovery would need
  Flask and netaddr, which the plugin leaves out.
- **No crash reports to Obico.** `sentry_opt = in` does nothing: the
  plugin has a no-op stand-in for sentry-sdk.
- **Memory.** On a 256 MiB printer the agent is the first process the
  kernel stops when memory runs out (`oom_score_adj` 1000), so Klipper
  keeps running.

## Licences

moonraker-obico is AGPL-3.0 (`agent/LICENSE.moonraker-obico`); the
libraries' licences are in `agent/licenses/`, their versions in
`agent/VERSIONS`. The Moonraker component (`moonraker/components/`) is
GPL-3.0, like Moonraker.

Use at your own risk: the plugin runs a remote-access agent on the
printer; the Obico server it links to can see and control the printer.
