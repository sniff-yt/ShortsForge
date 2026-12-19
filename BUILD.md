# Engine build

Built 2026-12-18 on Debian 13 (trixie) arm64, 2 cores, gcc 14.2.0. Rebuild with `engine/build.sh`
(sources go to `/tmp/src`, install goes to `engine/`; the system ffmpeg 7.1 is untouched).
Do not edit `build.sh` while it is running: bash reads scripts incrementally.

## Versions
- ffmpeg **8.1.4** (https://ffmpeg.org/releases/ffmpeg-8.1.4.tar.xz) + `engine/patches/*.patch`
- whisper.cpp master @ `c331e9c` (2026-12-11), shared libs (libwhisper 1.9.6, ggml 1.2.0) in `engine/lib`
- Models: `ggml-base.en.bin` (whisper, English, 148 MB), `face_detection_yunet_2023mar.onnx` (OpenCV zoo)
- System libs (apt): libass 0.17.3, x264 0.164, x265 4.1, SVT-AV1 2.3.0, vid.stab 1.10, zimg 3.0.5,
  freetype 26.2.20, harfbuzz 10.2.0, fribidi 1.0.16, fontconfig 2.15.0, lame, opus

## apt prerequisites
```
build-essential cmake nasm pkg-config git libass-dev libx264-dev libx265-dev libsvtav1enc-dev
libvidstab-dev libzimg-dev libfreetype-dev libharfbuzz-dev libfribidi-dev libfontconfig-dev
libmp3lame-dev libopus-dev espeak-ng fonts-dejavu-core
```

## whisper.cpp
```
cmake -S whisper.cpp -B whisper.cpp/build -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX=$PREFIX -DBUILD_SHARED_LIBS=ON \
  -DCMAKE_INSTALL_RPATH=$PREFIX/lib -DCMAKE_BUILD_WITH_INSTALL_RPATH=ON \
  -DWHISPER_BUILD_EXAMPLES=OFF -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_SERVER=OFF
cmake --build whisper.cpp/build -j2 && cmake --install whisper.cpp/build
```

## ffmpeg configure (exact)
```
PKG_CONFIG_PATH=$PREFIX/lib/pkgconfig ./configure --prefix=$PREFIX \
  --enable-gpl --enable-version3 \
  --enable-whisper \
  --enable-libass --enable-libfreetype --enable-libharfbuzz --enable-libfribidi --enable-libfontconfig \
  --enable-libx264 --enable-libx265 --enable-libsvtav1 \
  --enable-libvidstab --enable-libzimg \
  --enable-libmp3lame --enable-libopus \
  --disable-doc --disable-debug --disable-ffplay \
  --extra-cflags=-I$PREFIX/include \
  --extra-ldflags="-L$PREFIX/lib -Wl,-rpath,$PREFIX/lib"
make -j2 && make install
```
with `PREFIX=<repo>/engine` (build.sh works it out from its own location).
The rpath means `engine/bin/ffmpeg` finds libwhisper without `LD_LIBRARY_PATH`. If the project moves, rebuild.

License: GPL v3 build (private, server-side use, not distributed).

## Patches
- `0001-whisper-words-format-json-escape.patch` (libavfilter/af_whisper.c):
  - new `format=words`: turns on whisper token timestamps and writes one JSON line per token
    `{"start":ms,"end":ms,"p":prob,"seg":n,"text":" tok"}`, keeping the leading space so word
    boundaries can be rebuilt. This is what drives word-by-word captions.
  - `format=json` now escapes quotes/backslashes/control chars (stock 8.1.4 writes them raw, which
    breaks parsing on any quoted speech).
