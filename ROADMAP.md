# shortsforge roadmap

## v1 (done)
- [x] Engine: ffmpeg 8.1.4 from source, GPL, whisper.cpp filter, libass/x264/x265/svtav1/vidstab/zimg/freetype/harfbuzz/fribidi/fontconfig, installed in `engine/`
- [x] Engine patch 0001: whisper filter `format=words` (per-token timestamps as JSON lines) + proper JSON escaping
- [x] Recipe CLI (`bin/shortsforge render recipe.yaml`), YAML or JSON
- [x] Auto captions: whisper -> word timings -> TikTok-style word-by-word highlight ASS -> libass burn-in
- [x] Auto reframe 16:9 -> 9:16: centre crop, or YuNet face tracking with dead-zone + zero-phase smoothing, applied per frame via `sendcmd` -> `crop`
- [x] Dead-air cut: silencedetect -> padded keep-spans snapped to the frame grid -> trim + tiny xfade/acrossfade
- [x] Loudness: two-pass loudnorm to -14 LUFS / -1 dBTP
- [x] Presets: shorts / reels / tiktok (1080x1920, H.264 high, veryfast, crf 20, AAC 192k, +faststart)
- [x] Voiceover replace + simple music bed

## v2: motion and pacing
- [ ] Ken Burns / motion on AI stills via `zoompan` (presets: push-in, pull-out, pan-L/R, parallax-ish 2-layer)
- [ ] 40+ xfade transitions between clips with a `transition:` per input or `random` from a style pack
- [ ] Music ducking under speech via `sidechaincompress` (VO keyed), with attack/release presets
- [ ] Beat-synced cuts (onset detection on the music bed)
- [ ] Caption styles pack: karaoke fill (`\kf`), bounce/pop-in, emoji keywords, two-colour emphasis words, per-speaker colours

## v3: brand and batch
- [ ] Brand kit: logo watermark (corner + opacity), intro/outro bumpers, progress bar (`drawbox` driven by `t/duration`), brand fonts/colours
- [ ] Batch folder mode: watch or scan a folder, one recipe template, N outputs, job queue + resume
- [ ] Hook detection: pick the best 30-60 s from a long video (transcript scoring) and auto-title card

## v4: speed and quality
- [ ] GPU encode (NVENC / VAAPI / VideoToolbox) when the server has one; keep x264 fallback
- [ ] Engine patch: native word-level `whisper` output with `split_on_word` + VAD model by default
- [ ] Multi-face / speaker-aware reframe (active speaker from audio + mouth movement), split-screen layout for two faces
- [ ] Stabilisation pass (`vidstab`) for handheld sources
- [ ] HDR -> SDR tone-map via zimg/libplacebo for phone footage
