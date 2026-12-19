"""shortsforge command line."""
from __future__ import annotations

import argparse
import json
import sys

from . import __version__, engine, recipe


def main(argv=None):
    ap = argparse.ArgumentParser(prog="shortsforge", description="Recipe-driven shorts engine on a custom ffmpeg.")
    ap.add_argument("--version", action="version", version=f"shortsforge {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("render", help="render a recipe (YAML or JSON)")
    r.add_argument("recipe")
    r.add_argument("--clean", action="store_true", help="delete normalised intermediates afterwards")
    sub.add_parser("init", help="print a sample recipe")
    sub.add_parser("doctor", help="check the engine build")
    p = sub.add_parser("probe", help="print duration/streams of a media file")
    p.add_argument("file")
    a = ap.parse_args(argv)

    if a.cmd == "init":
        sys.stdout.write(recipe.SAMPLE)
    elif a.cmd == "doctor":
        ff = engine.ffmpeg_bin()
        print("ffmpeg:", ff)
        for f in ("whisper", "subtitles", "silencedetect", "loudnorm", "xfade", "sendcmd", "vidstabdetect", "zscale"):
            print(f"  {f:14s}", "yes" if engine.has_filter(f) else "MISSING")
        for m in ("ggml-base.en.bin", "face_detection_yunet_2023mar.onnx"):
            print(f"  model {m:36s}", "yes" if (engine.MODELS / m).exists() else "MISSING")
    elif a.cmd == "probe":
        info = engine.probe(a.file)
        print(json.dumps({"duration": float(info["format"]["duration"]),
                          "streams": [{k: s.get(k) for k in ("codec_type", "codec_name", "width", "height",
                                                              "r_frame_rate", "sample_rate")}
                                      for s in info["streams"]]}, indent=2))
    elif a.cmd == "render":
        from . import pipeline
        rec = recipe.load(a.recipe)
        rep = pipeline.render(rec, keep_work=not a.clean)
        print(json.dumps(rep, indent=2))
        if not all(o["duration_ok"] for o in rep["outputs"]):
            sys.exit(2)


if __name__ == "__main__":
    main()
