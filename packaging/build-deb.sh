#!/bin/bash
# Builds voice-typing_<version>_amd64.deb from the compiled engine, the app and the two small models that every language
# needs. The languages themselves are downloaded by the app.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")/.."
version=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' app/voice_typing.py)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
root="$work/root"
lib="$root/usr/lib/voice-typing"
install -Dm755 -s engine/target/release/voice-engine "$lib/voice-engine"
install -Dm755 app/voice_typing.py "$lib/voice_typing.py"
install -m644 app/languages.py app/texts.py app/wayland.py "$lib/"
for m in silero_vad.onnx tinylid.bin; do
    install -Dm644 "../tinyasr-models/$m" "$lib/models/$m"
done
install -Dm644 packaging/voice-typing.desktop "$root/usr/share/applications/voice-typing.desktop"
install -Dm644 packaging/voice-typing.svg "$root/usr/share/icons/hicolor/scalable/apps/voice-typing.svg"
install -Dm644 README.md "$root/usr/share/doc/voice-typing/README.md"
install -Dm644 ../tinyasr/LICENSE "$root/usr/share/doc/voice-typing/LICENSE"
mkdir -p "$root/usr/bin" "$root/DEBIAN"
ln -s ../lib/voice-typing/voice_typing.py "$root/usr/bin/voice-typing"
cat > "$root/DEBIAN/control" <<C
Package: voice-typing
Version: $version
Architecture: amd64
Maintainer: Local build <root@localhost>
Depends: python3, python3-pyqt6, python3-gi, xdotool, pipewire-bin, libx11-6, libxi6, libxtst6, libc6
Suggests: xwayland
Section: utils
Priority: optional
Installed-Size: $(du -sk "$root/usr" | cut -f1)
Description: Speak, and the text goes where your cursor is
 Works in any app on X11 and Wayland desktops, by a shortcut or a small bar.
 Knows 73 languages: each one is downloaded once, then everything works offline.
 Built on tinyasr (GPL-3.0-or-later).
C
chmod -R u=rwX,go=rX "$root"
dpkg-deb --root-owner-group -Zzstd -z9 --build "$root" "voice-typing_${version}_amd64.deb"
