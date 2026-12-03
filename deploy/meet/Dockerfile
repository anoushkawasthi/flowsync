# The meeting room: Chrome with two made-up sound devices, the bridge to the program, and the private view.
# It's built from the top folder of the repo. `deploy/compose.yml` runs it.

FROM scratch AS downloads
ADD --checksum=sha256:fad824640cf22c30d0107952e4fa725da307e249e3401ffce67106e9229d6c78 https://dl.google.com/linux/chrome/deb/pool/main/g/google-chrome-stable/google-chrome-stable_158.0.8127.107-1_amd64.deb /chrome.deb
# The private view's browser part.
ADD --checksum=sha256:32689f18d6abe96bc6530828a6bd0b9ae33bda07c083a6575ed255b5a8f2e903 https://registry.npmjs.org/@novnc/novnc/-/novnc-1.7.0.tgz /novnc.tgz

FROM debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0

ARG UID=1000
ARG GID=1000

# Debian as it was on this day, so a later build gives the same versions. The archive that remembers them is slow, so a
# file comes from the usual place while that still has the same one.
ARG DAY=20261201T000000Z
COPY deploy/meet/debian.sources deploy/meet/debian.preferences /tmp/
RUN --mount=type=bind,from=downloads,target=/downloads \
    sed "s/DAY/$DAY/" /tmp/debian.sources > /etc/apt/sources.list.d/debian.sources \
 && cp /tmp/debian.preferences /etc/apt/preferences.d/day \
 && apt-get -o Acquire::Retries=5 update \
 && apt-get -o Acquire::Retries=5 install -y --no-install-recommends \
      ca-certificates curl dbus procps python3 python3-venv \
      pipewire pipewire-pulse wireplumber pulseaudio-utils libpulse0 \
      tigervnc-standalone-server openbox x11-utils \
      fonts-noto-core fonts-noto-color-emoji \
      /downloads/chrome.deb \
 && rm -rf /var/lib/apt/lists/* /etc/apt/sources.list.d/google-chrome* \
 && mkdir /opt/novnc \
 && tar -xzf /downloads/novnc.tgz -C /opt/novnc --strip-components=1

COPY deploy/meet/requirements.txt /opt/requirements.txt
RUN python3 -m venv /opt/python \
 && /opt/python/bin/pip install --no-cache-dir --require-hashes --only-binary :all: -r /opt/requirements.txt

RUN groupadd -g "$GID" room && useradd -m -u "$UID" -g "$GID" room

COPY deploy/meet/room/pipewire-pulse.conf /etc/pipewire/pipewire-pulse.conf.d/50-room.conf
COPY deploy/meet/room/wireplumber.conf /etc/wireplumber/wireplumber.conf.d/50-room.conf
COPY deploy/meet/room/openbox.xml /etc/xdg/openbox/rc.xml
COPY deploy/meet/room/policy.json /etc/opt/chrome/policies/managed/room.json
COPY deploy/meet/room /opt/room
COPY design/look/fonts/familjen-grotesk.woff2 design/look/marks/buildberry.svg /opt/room/web/
COPY contracts/brand.json /opt/buildberry/contracts/brand.json
COPY agent/src /opt/buildberry/agent/src

# The add-on that joins calls and raises Google Meet's hand. `addon.sh` says how Chrome gets it.
COPY meet-helper/addon /opt/addon
COPY deploy/meet/addon.sh /tmp/
RUN /tmp/addon.sh

USER room
ENV XDG_RUNTIME_DIR=/run/room DISPLAY=:1 LANG=C.UTF-8 PATH=/opt/python/bin:/usr/bin:/bin \
    PYTHONPATH=/opt/buildberry/agent/src PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["/opt/room/start.sh"]
