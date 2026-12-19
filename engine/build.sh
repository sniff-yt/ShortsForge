#!/usr/bin/env bash
# Rebuilds the shortsforge engine: whisper.cpp + ffmpeg 8.1.4 (GPL, whisper filter).
# Sources are built on local disk (/tmp/src) and installed into engine/.
set -euo pipefail
P="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"   # repo root
PREFIX=$P/engine
SRC="${SRC:-/tmp/src}"
FFVER=8.1.4
mkdir -p "$SRC" "$PREFIX"
cd "$SRC"
[ -d whisper.cpp ] || git clone --depth 1 https://github.com/ggml-org/whisper.cpp.git
[ -d ffmpeg-$FFVER ] || { curl -fL -o ffmpeg.tar.xz https://ffmpeg.org/releases/ffmpeg-$FFVER.tar.xz && tar xf ffmpeg.tar.xz; }

echo "== whisper.cpp $(git -C whisper.cpp log -1 --format=%h) =="
cmake -S whisper.cpp -B whisper.cpp/build -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$PREFIX" -DBUILD_SHARED_LIBS=ON \
  -DCMAKE_INSTALL_RPATH="$PREFIX/lib" -DCMAKE_BUILD_WITH_INSTALL_RPATH=ON \
  -DWHISPER_BUILD_EXAMPLES=OFF -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_SERVER=OFF
cmake --build whisper.cpp/build -j"$(nproc)"
cmake --install whisper.cpp/build

echo "== ffmpeg $FFVER =="
export PKG_CONFIG_PATH="$PREFIX/lib/pkgconfig:${PKG_CONFIG_PATH:-}"
cd ffmpeg-$FFVER
# shortsforge patches (idempotent: skip if already applied)
for p in "$PREFIX"/patches/*.patch; do
  patch -p1 -N --dry-run -s < "$p" >/dev/null 2>&1 && patch -p1 -N < "$p" || echo "patch already applied: $(basename "$p")"
done
./configure --prefix="$PREFIX" \
  --enable-gpl --enable-version3 \
  --enable-whisper \
  --enable-libass --enable-libfreetype --enable-libharfbuzz --enable-libfribidi --enable-libfontconfig \
  --enable-libx264 --enable-libx265 --enable-libsvtav1 \
  --enable-libvidstab --enable-libzimg \
  --enable-libmp3lame --enable-libopus \
  --disable-doc --disable-debug --disable-ffplay \
  --extra-cflags="-I$PREFIX/include" \
  --extra-ldflags="-L$PREFIX/lib -Wl,-rpath,$PREFIX/lib"
make -j"$(nproc)"
make install
"$PREFIX/bin/ffmpeg" -hide_banner -filters | grep -E "whisper|subtitles|vidstab|loudnorm|xfade"
"$P/engine/fetch-models.sh"
echo BUILD_DONE
