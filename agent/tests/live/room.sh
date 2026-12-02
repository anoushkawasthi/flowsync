#!/usr/bin/env bash
# The pretend room, inside a container that has PipeWire and Chrome: what Chrome plays comes back into its microphone,
# weaker and later, as from a speaker on the table. What's played into the sink `people` is what people in it say.
#
#   room.sh <chrome's folder> <echo's volume in percent>     It ends when its input is closed.
set -euo pipefail
profile=$1 echo=$2
export XDG_RUNTIME_DIR=/tmp/run DBUS_SESSION_BUS_ADDRESS=unix:path=/tmp/run/bus HOME=/tmp
mkdir -p -m 700 "$XDG_RUNTIME_DIR"
until_ok() { for _ in $(seq 100); do "$@" >/dev/null 2>&1 && return; sleep 0.1; done; echo "room.sh: no $1" >&2; exit 1; }

dbus-daemon --session --address="$DBUS_SESSION_BUS_ADDRESS" --fork --nopidfile
pipewire >/dev/null 2>&1 &
until_ok test -S "$XDG_RUNTIME_DIR/pipewire-0"
wireplumber >/dev/null 2>&1 &
pipewire-pulse >/dev/null 2>&1 &
until_ok pactl info
for sink in speaker people air; do pactl load-module module-null-sink "sink_name=$sink" >/dev/null; done
pactl load-module module-remap-source master=air.monitor source_name=microphone >/dev/null
until_ok pactl set-default-sink speaker
until_ok pactl set-default-source microphone
way() { # from, to, seconds later
  pw-loopback --capture "$1" --playback "$2" --delay "$3" --name "$1-$3" --channels 1 --latency 10 \
    --capture-props 'stream.capture.sink=true node.passive=false' --playback-props "node.name=way-$1-$3" &
}
way people air 0
# Straight from the speaker, and once more from a wall.
way speaker air 0.04
way speaker air 0.075
volume() { until_ok sh -c "pactl list sink-inputs | grep -q 'node.name = \"$1\"'"
  pactl set-sink-input-volume "$(pactl list sink-inputs | awk -v name="\"$1\"" \
    '/^Sink Input/{sub("#","",$3); id=$3} $1=="node.name" && $3==name{print id}')" "$2%"; }
volume way-speaker-0.04 "$echo"
volume way-speaker-0.075 $((echo / 3))

google-chrome-stable --headless=new --no-sandbox --disable-gpu --no-first-run --use-fake-ui-for-media-stream \
  --remote-debugging-port=0 --user-data-dir="$profile" about:blank >/tmp/chrome.log 2>&1 &
# Each line of the input is a sound file that people say now.
while read -r file; do paplay --device=people "$file" & done
