#!/usr/bin/env bash
# Starts the room: sound, screen, private view, bridge and Chrome. Chrome and the bridge start again by themselves. If
# another part stops, the script ends and Docker starts the room again.
set -euo pipefail
cd /tmp

until_ok() { # what command...
  local what=$1; shift
  for _ in $(seq 100); do "$@" >/dev/null 2>&1 && return; sleep 0.1; done
  echo "room: $what did not start" >&2; exit 1
}

# Everything listens on files in this folder, which only the container has. The network is the whole server's.
export DBUS_SESSION_BUS_ADDRESS=unix:path=$XDG_RUNTIME_DIR/bus
dbus-daemon --session --address="$DBUS_SESSION_BUS_ADDRESS" --fork --nopidfile

# Chrome plays into `ears`, which the bridge listens to. The bridge speaks into `mouth`, and `microphone` is what Chrome
# hears of that. Nothing leads from one to the other, so the agent can't hear itself.
pipewire & parts=($!)
until_ok pipewire test -S "$XDG_RUNTIME_DIR/pipewire-0"
wireplumber & parts+=($!)
pipewire-pulse & parts+=($!)
until_ok sound pactl info
pactl load-module module-null-sink sink_name=ears sink_properties=device.description=Room-Speaker >/dev/null
pactl load-module module-null-sink sink_name=mouth sink_properties=device.description=Only-for-the-agent >/dev/null
pactl load-module module-remap-source master=mouth.monitor source_name=microphone source_properties=device.description=Room-Microphone >/dev/null
defaults() {
  pactl set-default-sink ears
  pactl set-default-source microphone
  [[ $(pactl get-default-sink) == ears && $(pactl get-default-source) == microphone ]]
}
until_ok "the sound devices" defaults

# `-nolisten local` closes the one socket that isn't a file, and that every program on the server could open.
Xvnc "$DISPLAY" -geometry 1280x800 -depth 24 -FrameRate 20 -SecurityTypes None \
  -rfbport -1 -rfbunixpath "$XDG_RUNTIME_DIR/screen" -rfbunixmode 0600 -nolisten tcp -nolisten local &
parts+=($!)
until_ok screen xdpyinfo
openbox & parts+=($!)

python3 /opt/room/view.py & parts+=($!)

again() { # command... It's started again whenever it ends, until the room stops.
  local one
  trap 'kill -TERM "$one" 2>/dev/null; wait "$one"; exit 0' TERM
  while true; do
    "$@" & one=$!
    wait "$one" || true
    sleep 1
  done
}
again python3 -m buildberry.cli bridge --program "$ROOM_PROGRAM" --ears ears.monitor --mouth mouth \
  --stream-file /data/bridge/stream.json --status-file "$XDG_RUNTIME_DIR/bridge.json" & bridge=$!

# The lock is left over when the room was cut off. Only this container uses the profile.
rm -f /data/profile/Singleton*
again google-chrome-stable --user-data-dir=/data/profile --password-store=basic --no-first-run \
  --no-default-browser-check --start-maximized "$ROOM_OPENS" 2>/dev/null & chrome=$!

# On a stop, Chrome closes first so that it saves its profile.
stop() { kill -TERM "$chrome" "$bridge" 2>/dev/null || true; wait "$chrome" "$bridge" || true; }
trap 'stop; kill "${parts[@]}" 2>/dev/null || true; exit 0' TERM INT
wait -n "${parts[@]}" || true
echo "room: a part stopped, so the room starts again" >&2
stop
exit 1
