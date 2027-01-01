#!/bin/bash
# Builds cosquad-typing_<version>_windows.exe on Linux: the engine, the app, and the parts of Python and PyQt6 that it needs.
# Needs Rust with the target x86_64-pc-windows-gnu, mingw-w64, nsis, unzip and curl.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")/.."
packaging/get-models.sh
version=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' app/cosquad_typing.py)
parts=build/windows/parts
mkdir -p "$parts"

get() { # the file's checksum and address
    local file="$parts/${2##*/}"
    if ! echo "$1  $file" | sha256sum --check --status 2>/dev/null; then
        curl -fsSL --retry 3 -o "$file.part" "$2"
        echo "$1  $file.part" | sha256sum --check --status || { echo "${2##*/} has a wrong checksum" >&2; exit 1; }
        mv "$file.part" "$file"
    fi
}
pypi=https://files.pythonhosted.org/packages
get 90905e64a840557d8c1bc4f5b74db3d7ee85e3ffb217611cac1c7813acea4159 https://www.python.org/ftp/python/3.14.10/python-3.14.10-embed-amd64.zip &
get bd11b459c54dca068e988a42cf838303334f0d441b9d16d92ae6719fcb5ac6ba $pypi/6f/85/dd9f03d78d87460e109e0121cd6201c5802bdd655656bf2780e964870fea/pyqt6-6.11.0-cp310-abi3-win_amd64.whl &
get 4b424ed1babbef07133eb2a4174c56c848d518767bca8e759aca2c8c9c313636 $pypi/f6/56/62457dd9b5738f65b9fb4ac6b3120bc0bfa0bc335857fdd456b94b0a6079/pyqt6_qt6-6.11.2-py3-none-win_amd64.whl &
get 0dc243ede269ae7786002e98a647a823ae82c64fda0948491696ab1f69ea3d9e $pypi/d3/31/ff2980af4bcf15435a65fde29ef38b46051597a511fa07a731c65460b21a/pyqt6_sip-13.13.2-cp314-cp314-win_amd64.whl &
for job in $(jobs -p); do wait "$job"; done

(cd engine && cargo build --release --locked --target x86_64-pc-windows-gnu)

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
root="$work/root"
runtime="$root/runtime"
mkdir -p "$runtime" "$root/app/models" "$root/licenses"
unzip -q "$parts"/python-*.zip python314.dll python314.zip python3.dll 'vcruntime140*.dll' libffi-8.dll _ctypes.pyd _queue.pyd \
    _socket.pyd select.pyd unicodedata.pyd LICENSE.txt -d "$runtime"
mv "$runtime/LICENSE.txt" "$root/licenses/Python.txt"
printf 'python314.zip\n.\n..\\app\n' > "$runtime/python314._pth"
unzip -q "$parts"/pyqt6-*.whl PyQt6/__init__.py PyQt6/Qt{Core,Gui,Network,Widgets}.pyd -d "$runtime"
unzip -q "$parts"/pyqt6_sip-*.whl 'PyQt6/sip*.pyd' -d "$runtime"
unzip -qp "$parts"/pyqt6-*.whl '*.dist-info/licenses/LICENSE' > "$root/licenses/PyQt6.txt"
unzip -qp "$parts"/pyqt6_sip-*.whl '*.dist-info/licenses/LICENSE' > "$root/licenses/PyQt6-sip.txt"
unzip -qp "$parts"/pyqt6_qt6-*.whl '*.dist-info/LICENSE' > "$root/licenses/Qt.txt"
unzip -q "$parts"/pyqt6_qt6-*.whl PyQt6/Qt6/bin/Qt6{Core,Gui,Network,Widgets}.dll 'PyQt6/Qt6/bin/[mv][sc]*140*.dll' \
    PyQt6/Qt6/plugins/platforms/qwindows.dll PyQt6/Qt6/plugins/tls/qschannelbackend.dll -d "$runtime"

install -m644 app/*.py "$root/app/"
install -m755 engine/target/x86_64-pc-windows-gnu/release/voice-engine.exe "$root/app/"
x86_64-w64-mingw32-strip "$root/app/voice-engine.exe"
install -m644 models/silero_vad.onnx models/tinylid.bin "$root/app/models/"
install -m644 licenses/* "$root/licenses/"
sed 's/$/\r/' LICENSE > "$root/LICENSE.txt"
sed 's/$/\r/' THIRD-PARTY.md > "$root/THIRD-PARTY.txt"

numbers="${version//./,},0"
x86_64-w64-mingw32-windres -I packaging/windows -DNUMBERS="$numbers" -DVERSION="\\\"$version\\\"" packaging/windows/launcher.rc "$work/launcher.o"
x86_64-w64-mingw32-gcc -O2 -Wall -Wextra -municode -mwindows -static -s -DPYTHON='L"python314.dll"' packaging/windows/launcher.c "$work/launcher.o" \
    -o "$root/Cosquad Typing.exe"

out="$PWD/cosquad-typing_${version}_windows.exe"
rm -f "$out"
makensis -V2 -INPUTCHARSET UTF8 -DVERSION="$version" -DFILES="$root" -DSIZE="$(du -sk "$root" | cut -f1)" -DOUT="$out" packaging/windows/installer.nsi
ls -l "$out"
