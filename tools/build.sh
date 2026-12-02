#!/bin/sh
# Build the Kiln OS plugin "obico" into out/obico: the plugin's own files,
# moonraker-obico at a pinned tag with patches/ applied, and the pure-Python
# libraries it needs (pinned as in its requirements.txt) in agent/lib.
#
# The printer has no pip and no compiler: everything goes in the plugin.
# Left out on purpose: Flask and netaddr (printer discovery, not used: the
# plugin links with OBICO_LINK CODE=...), sentry-sdk (a no-op stand-in in
# agent/lib/sentry_sdk), Janus (WebRTC streaming; the webcam goes as
# snapshots).
#
# usage: tools/build.sh [OUT]   (default out/obico)
set -eu

AGENT_REPO=https://github.com/TheSpaghettiDetective/moonraker-obico.git
AGENT_TAG=v2.2.8

top=$(cd "$(dirname "$0")/.." && pwd)
out=${1:-$top/out/obico}
VERSION=${VERSION:-$(git -C "$top" describe --tags --always 2>/dev/null || echo dev)}
work=$top/out/work

# Pinned as moonraker-obico 2.2.8's requirements.txt, plus what those need
# (urllib3, idna, charset_normalizer, certifi for requests; six,
# python-dateutil for bson)
LIBS="
requests==2.26.0
urllib3==1.26.20
idna==3.10
charset_normalizer==2.0.12
certifi==2025.11.12
websocket-client==1.2.1
backoff==1.11.1
pathvalidate==2.5.0
bson==0.5.10
six==1.17.0
python-dateutil==2.9.0.post0
sarge==0.1.6
"

rm -rf "$out" "$work"
mkdir -p "$out" "$work"

# The plugin's own files
cp -a "$top/plugin/." "$out/"

# moonraker-obico at the tag, patched
git clone -q --depth 1 --branch "$AGENT_TAG" "$AGENT_REPO" "$work/moonraker-obico"
for p in "$top"/patches/*.patch; do
	[ -e "$p" ] || continue
	git -C "$work/moonraker-obico" apply "$p"
done
cp -a "$work/moonraker-obico/moonraker_obico" "$out/agent/lib/"
cp "$work/moonraker-obico/LICENSE" "$out/agent/LICENSE.moonraker-obico"
# bin/: prebuilt Janus for ARM boards and the ffmpeg wrapper for video
# streaming (56 MB). Neither runs here: the plugin turns video streaming off
# and sends snapshots
rm -rf "$out/agent/lib/moonraker_obico/bin"

# The libraries: pure Python, so the host's pip installs them for the
# printer's Python as well
# shellcheck disable=SC2086
python3 -m pip install --quiet --no-deps --no-compile --disable-pip-version-check \
	--target "$work/lib" $LIBS
for d in "$work"/lib/*; do
	case "$(basename "$d")" in
	bin|*.dist-info|*.egg-info|__pycache__) continue ;;
	esac
	cp -a "$d" "$out/agent/lib/"
done
# Their licences, one file per library
mkdir -p "$out/agent/licenses"
for d in "$work"/lib/*.dist-info; do
	n=$(basename "$d" .dist-info)
	for f in "$d"/LICENSE* "$d"/licenses/* "$d"/COPYING*; do
		[ -f "$f" ] && cp "$f" "$out/agent/licenses/$n-$(basename "$f")"
	done
done

# No compiled code may ride along (the printer is MIPS)
if find "$out" -name '*.so' -o -name '*.pyd' | grep -q .; then
	echo "build: compiled modules in $out" >&2
	exit 1
fi
find "$out" -name __pycache__ -type d -prune -exec rm -rf {} +

printf '%s\n' "moonraker-obico $AGENT_TAG" $LIBS | grep . > "$out/agent/VERSIONS"
sed -i "s/@VERSION@/$VERSION/" "$out/plugin.json"
printf 'plugin %s (%s), moonraker-obico %s\n' "$VERSION" \
	"$(git -C "$top" rev-parse --short HEAD 2>/dev/null || echo none)" "$AGENT_TAG" > "$out/BUILD"
rm -rf "$work"
echo "built $out ($(du -sh "$out" | cut -f1))"
