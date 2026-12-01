# kiln-obico

The Kiln OS plugin "obico": moonraker-obico on the Flashforge AD5X.

- `plugin/`: the plugin's own files (what ends up in
  `/data/ad5x/plugins/obico`, with the agent and libraries added).
- `patches/`: changes to moonraker-obico, applied by the build.
- `tools/build.sh`: builds `out/obico`: the plugin, moonraker-obico at a
  pinned tag, and its pure-Python libraries.

See `plugin/README.md` for what the plugin does and how to link a printer.
