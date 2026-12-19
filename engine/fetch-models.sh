#!/usr/bin/env bash
# Downloads the models shortsforge needs into engine/models (skips files already present).
set -euo pipefail
M="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/models"
mkdir -p "$M"
WHISPER_MODEL="${WHISPER_MODEL:-base.en}"   # tiny.en | base.en | small.en ...
get() { [ -s "$M/$1" ] && { echo "have $1"; return; }; echo "fetching $1"; curl -fL --retry 3 -o "$M/$1.part" "$2" && mv "$M/$1.part" "$M/$1"; }
get "ggml-$WHISPER_MODEL.bin" "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-$WHISPER_MODEL.bin"
get face_detection_yunet_2023mar.onnx "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
ls -l "$M"
