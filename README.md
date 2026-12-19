# shortsforge

Private, server-side shorts engine for AI video and shorts creators: a custom
ffmpeg 8 build (with an in-engine whisper transcriber) driven by a recipe CLI.

One recipe in, a finished 9:16 short out: dead air cut, word-by-word captions
burned in, the speaker kept in frame, loudness at -14 LUFS, platform presets.

## Install

Tested on Debian 13 / Ubuntu 24.04+ (arm64 and x86_64). The engine is a GPL v3
ffmpeg build for private, server-side use; nothing here replaces your system ffmpeg.

**1. Clone**

```bash
git clone https://github.com/sniff-yt/ShortsForge.git
cd ShortsForge
```

**2. System packages** (build tools, codec and text libraries, a caption font)

```bash
sudo apt update
sudo apt install -y build-essential cmake nasm pkg-config git curl python3 python3-pip \
  libass-dev libx264-dev libx265-dev libsvtav1enc-dev libvidstab-dev libzimg-dev \
  libfreetype-dev libharfbuzz-dev libfribidi-dev libfontconfig-dev \
  libmp3lame-dev libopus-dev fonts-dejavu-core
```

Optional: `espeak-ng` (only to regenerate the test clip).

**3. Build the engine** (whisper.cpp, then ffmpeg 8.1.4 with our patches; also downloads models)

```bash
nohup engine/build.sh > engine/build.log 2>&1 &   # ~15 min on 4 cores, ~30 on 2
tail -f engine/build.log                          # wait for BUILD_DONE
```

Everything installs into `engine/` (`engine/bin/ffmpeg`, `engine/lib`), with an rpath
baked in, so no `LD_LIBRARY_PATH` is needed. If you move the repo folder, re-run
`engine/build.sh`. Sources are built in `/tmp/src` (override with `SRC=/path`).

Models only (if the engine is already built): `engine/fetch-models.sh`.
Use a different whisper model with `WHISPER_MODEL=small.en engine/fetch-models.sh`
and set `captions.model` in your recipe.

**4. Python dependencies** (Python 3.10+)

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
```

**5. Check and test**

```bash
bin/shortsforge doctor                    # every filter and model should say OK
bin/shortsforge render recipes/demo.yaml  # writes out/demo_shorts.mp4
```

Optional: put the CLI on your PATH with `ln -s "$PWD/bin/shortsforge" ~/.local/bin/shortsforge`.

**Troubleshooting**

- `ERROR: whisper not found using pkg-config`: whisper.cpp did not install; check the top of `engine/build.log`.
- `doctor` says a filter is missing: a `-dev` package from step 2 was missing at configure time; install it and re-run `engine/build.sh`.
- `error while loading shared libraries: libwhisper.so`: the repo moved after building; re-run `engine/build.sh`.
- No face tracking: check `engine/models/face_detection_yunet_2023mar.onnx` exists (`engine/fetch-models.sh`).

## Layout

| Path | What it is |
| --- | --- |
| `engine/fetch-models.sh` | Downloads the whisper + face models (not stored in git) |
| `engine/build.sh` | Rebuilds whisper.cpp + ffmpeg 8.1.4 into `engine/` (applies `engine/patches/`) |
| `engine/bin/ffmpeg` | The custom engine (never replaces the system ffmpeg) |
| `engine/patches/` | Our changes to ffmpeg source (0001: whisper `format=words`, JSON escaping) |
| `engine/models/` | `ggml-base.en.bin` (whisper), `face_detection_yunet_2023mar.onnx` (faces) |
| `shortsforge/` | Python package (`recipe`, `deadair`, `captions`, `reframe`, `pipeline`, `cli`) |
| `bin/shortsforge` | CLI entry point |
| `recipes/` | Recipes; `demo.yaml` is the end-to-end test |
| `tests/assets/` | Test clip and its sources |
| `BUILD.md` | Exact configure flags and versions |
| `ROADMAP.md` | What comes next |

## Usage

```bash
bin/shortsforge doctor                 # check engine filters + models
bin/shortsforge init > recipes/my.yaml # sample recipe
bin/shortsforge render recipes/my.yaml # render; prints a JSON report
bin/shortsforge probe out/demo_shorts.mp4
```

Face tracking uses the YuNet DNN model (recent OpenCV wheels have no Haar cascades).

Set `SHORTSFORGE_FFMPEG=/path/to/ffmpeg` to override the engine. Everything except
captions works on a stock ffmpeg 7; captions need the whisper filter (ffmpeg 8+).

## Sample recipe

```yaml
name: demo
inputs:
  - clip: ../tests/assets/sample_16x9.mp4   # clips and/or stills, in order
  # - image: art/still_01.png
  #   duration: 4
voiceover: null          # replaces the clips' own audio when set
music:
  path: null             # looped bed, faded out at the end
  volume: 0.12
deadair:
  enabled: true
  noise_db: -35          # quieter than this is silence
  min_silence: 0.45      # seconds of quiet before a cut
  pad: 0.12              # breathing room kept around speech
  crossfade: 0.06        # tiny A/V crossfade at each cut
captions:
  enabled: true
  words_per_line: 3
  font: DejaVu Sans
  size: 92
  color: "#FFFFFF"
  highlight: "#FFE600"
  position: 0.70         # 0 = top, 1 = bottom
  uppercase: true
reframe:
  mode: auto             # auto | track | center | none
loudness:
  target: -14
outputs:
  - preset: shorts       # shorts | reels | tiktok
    path: ../out/{name}_shorts.mp4
```

Relative paths resolve against the recipe file.

## How a render works

1. **Normalise** every input to one canvas (first clip's size), 30 fps, 48 kHz stereo; stills loop for `duration`; concat into a master. A voiceover replaces the audio and the last frame is held if the picture runs short.
2. **Dead-air cut**: `silencedetect` gives silences; the speech between them is padded, merged, snapped to the frame grid. The same spans drive `trim`+`xfade` (video) and `atrim`+`acrossfade` (audio), so both come out the same length.
3. **Captions**: the cut audio goes through the engine's `whisper` filter with our `format=words` patch, which writes one JSON line per token with its own timestamps. Tokens are merged into words, grouped into short lines (breaking on pauses and sentence ends), and written as ASS where the active word turns highlight-colour and pops 112%. libass burns it in at 1080x1920.
4. **Audio master**: optional music bed mixed under, then two-pass `loudnorm` (measure, then linear) to -14 LUFS / -1 dBTP.
5. **Reframe**: YuNet samples faces at 6 fps on the master; times are mapped onto the cut timeline; a dead-zone ignores wobble, a forward+backward exponential filter smooths with no lag, and one `sendcmd` line per changed frame moves `crop@rf`. Under 30% face coverage it falls back to a centre crop.
6. **Encode** once per distinct preset in a single filter pass (cut, crop, scale, captions), H.264 high, `-preset veryfast -crf 20`, AAC 192k, `+faststart`; the output duration is checked against the expected cut length.

Intermediates and logs land in `<output dir>/.work/<name>/` (`report.json`, `words.json`, `captions.ass`, `crop.cmd`, `logs/*.log`).
