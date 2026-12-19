"""Recipe loading: YAML or JSON, merged over defaults, paths resolved against the recipe file."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import yaml

from .engine import MODELS

PRESETS = {
    # All three platforms ingest 9:16 1080x1920 H.264/AAC; they re-encode on upload.
    "shorts": {"w": 1080, "h": 1920, "fps": 30, "crf": 20, "preset": "veryfast", "abr": "192k", "max_s": 180},
    "reels":  {"w": 1080, "h": 1920, "fps": 30, "crf": 20, "preset": "veryfast", "abr": "192k", "max_s": 180},
    "tiktok": {"w": 1080, "h": 1920, "fps": 30, "crf": 20, "preset": "veryfast", "abr": "192k", "max_s": 600},
}

DEFAULTS = {
    "name": "short",
    "inputs": [],                 # [{clip: path} | {image: path, duration: 4}]
    "voiceover": None,            # path; replaces the clips' own audio
    "music": {"path": None, "volume": 0.12, "fade_out": 1.5},
    "canvas": None,               # [w, h] for normalisation; default = first clip's size
    "fps": 30,
    "deadair": {"enabled": True, "noise_db": -35, "min_silence": 0.45, "pad": 0.12, "crossfade": 0.06},
    "captions": {
        "enabled": True,
        "model": str(MODELS / "ggml-base.en.bin"),
        "language": "en",
        "words_per_line": 3,
        "max_gap": 0.6,
        "font": "DejaVu Sans",
        "size": 92,
        "color": "#FFFFFF",
        "highlight": "#FFE600",
        "outline": 7,
        "shadow": 3,
        "position": 0.70,         # vertical centre of the caption line, 0=top 1=bottom
        "uppercase": True,
        "pop": 1.12,              # scale of the active word
    },
    "reframe": {"mode": "auto", "sample_fps": 6, "smoothing": 0.9, "deadzone": 0.04,
                "min_face_ratio": 0.3,
                "face_model": str(MODELS / "face_detection_yunet_2023mar.onnx")},
    "loudness": {"enabled": True, "target": -14.0, "true_peak": -1.0, "lra": 11.0},
    "outputs": [{"preset": "shorts", "path": "out/{name}_shorts.mp4"}],
}


def _merge(base, over):
    if isinstance(base, dict) and isinstance(over, dict):
        out = copy.deepcopy(base)
        for k, v in over.items():
            out[k] = _merge(base.get(k), v) if k in base else v
        return out
    return copy.deepcopy(over) if over is not None else copy.deepcopy(base)


def load(path: str | Path) -> dict:
    path = Path(path).resolve()
    text = path.read_text()
    data = json.loads(text) if path.suffix == ".json" else yaml.safe_load(text)
    r = _merge(DEFAULTS, data or {})
    base = path.parent

    def res(p):
        if p is None:
            return None
        q = Path(p).expanduser()
        return str(q if q.is_absolute() else (base / q).resolve())

    for item in r["inputs"]:
        if "clip" in item:
            item["clip"] = res(item["clip"])
        elif "image" in item:
            item["image"] = res(item["image"])
            item.setdefault("duration", 4.0)
        else:
            raise ValueError(f"input needs 'clip' or 'image': {item}")
    if not r["inputs"]:
        raise ValueError("recipe has no inputs")
    r["voiceover"] = res(r["voiceover"])
    r["music"]["path"] = res(r["music"]["path"])
    r["captions"]["model"] = res(r["captions"]["model"])
    r["reframe"]["face_model"] = res(r["reframe"]["face_model"])
    for o in r["outputs"]:
        if o.get("preset", "shorts") not in PRESETS:
            raise ValueError(f"unknown preset {o.get('preset')}; choose {list(PRESETS)}")
        o.setdefault("preset", "shorts")
        o["path"] = res(o["path"].format(name=r["name"]))
    r["_recipe_dir"] = str(base)
    return r


SAMPLE = """\
# shortsforge recipe
name: demo
inputs:
  - clip: tests/assets/sample_16x9.mp4      # video clips and/or stills, in order
  # - image: art/still_01.png
  #   duration: 4
voiceover: null          # path to a VO track; replaces the clips' own audio
music:
  path: null             # background bed, looped and faded out
  volume: 0.12
deadair:
  enabled: true
  noise_db: -35          # below this counts as silence
  min_silence: 0.45      # seconds of quiet before we cut
  pad: 0.12              # breathing room kept around speech
  crossfade: 0.06        # tiny A/V crossfade at each cut
captions:
  enabled: true
  words_per_line: 3
  font: DejaVu Sans
  size: 92
  color: "#FFFFFF"
  highlight: "#FFE600"
  position: 0.70
  uppercase: true
reframe:
  mode: auto             # auto | track | center | none
loudness:
  target: -14
outputs:
  - preset: shorts       # shorts | reels | tiktok  (1080x1920 H.264, veryfast, crf 20, +faststart)
    path: out/{name}_shorts.mp4
"""
