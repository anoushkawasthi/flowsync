#!/usr/bin/env bash
# Packs the add-on while the image is built, and tells Chrome to have it and which program it may talk to.
#
# Chrome only takes a packed add-on, and the key that it's packed with decides its ID. Each build makes a new key and
# throws it away. So a changed add-on has a new ID, and Chrome takes the old one out of its profile by itself.
set -euo pipefail

folder=/opt/addon
# Only this step has no sandbox, because it runs as root. It packs a few files and opens no page.
google-chrome-stable --no-sandbox --headless --no-message-box --user-data-dir=/tmp/pack --pack-extension=$folder
id=$(openssl pkey -in $folder.pem -pubout -outform DER | sha256sum | head -c 32 | tr 0-9a-f a-p)
version=$(python3 -c "import json; print(json.load(open('$folder/manifest.json'))['version'])")
rm -r $folder.pem /tmp/pack

cat > $folder.xml <<END
<?xml version="1.0" encoding="UTF-8"?>
<gupdate xmlns="http://www.google.com/update2/response" protocol="2.0">
  <app appid="$id"><updatecheck codebase="file://$folder.crx" version="$version"/></app>
</gupdate>
END
cat > /etc/opt/chrome/policies/managed/addon.json <<END
{ "ExtensionInstallForcelist": ["$id;file://$folder.xml"] }
END
mkdir -p /etc/opt/chrome/native-messaging-hosts
cat > /etc/opt/chrome/native-messaging-hosts/meeting_room.hand.json <<END
{
  "name": "meeting_room.hand",
  "description": "Says whether the agent's hand is up and which call it's wanted in",
  "path": "/opt/room/hand.py",
  "type": "stdio",
  "allowed_origins": ["chrome-extension://$id/"]
}
END
chmod 644 $folder.crx
