#!/bin/bash
# Downloads the two small models that every language needs into models/, and checks them.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")/.."
revision=0b8ad96c026b90e3d47e20fa2b3d7b0c87a68239
mkdir -p models
get() {
    if ! echo "$2  models/$1" | sha256sum --check --status 2>/dev/null; then
        curl -fsSL "https://huggingface.co/TelegramMessenger/TinyASR/resolve/$revision/models/$1.gz" | gunzip > "models/$1.part"
        echo "$2  models/$1.part" | sha256sum --check --status || { echo "$1 has a wrong checksum" >&2; exit 1; }
        mv "models/$1.part" "models/$1"
    fi
}
get silero_vad.onnx f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31
get tinylid.bin fd4535843d26625a3267b5ca269e145007c62188da718672930bb409653e64bc
