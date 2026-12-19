"""Auto captions: whisper filter (patched 'words' format) -> word timings -> TikTok-style ASS."""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import engine


def transcribe_words(audio: Path, model: str, language: str, out_jsonl: Path, log: Path) -> list[dict]:
    if not engine.has_filter("whisper"):
        raise engine.EngineError("this ffmpeg has no whisper filter; build engine/ (ffmpeg 8 + --enable-whisper)")
    out_jsonl.unlink(missing_ok=True)
    af = ("aresample=16000,aformat=sample_fmts=flt:channel_layouts=mono,"
          f"whisper=model={engine.fesc(model)}:language={language}:queue=30:use_gpu=0"
          f":destination={engine.fesc(out_jsonl)}:format=words")
    engine.run(["-i", str(audio), "-vn", "-af", af, "-f", "null", "-"], log, label="whisper")
    tokens = []
    for line in out_jsonl.read_text().splitlines():
        line = line.strip()
        if line:
            tokens.append(json.loads(line))
    return tokens_to_words(tokens)


_PUNCT = re.compile(r"^[^\w']+$")


def tokens_to_words(tokens: list[dict]) -> list[dict]:
    """Merge whisper sub-word tokens into words. A token starting with a space starts a word;
    pure punctuation glues onto the previous word."""
    words: list[dict] = []
    for tk in tokens:
        raw = tk["text"]
        if not raw.strip() or raw.strip().startswith("[_") or raw.strip().startswith("<|"):
            continue
        st, en = tk["start"] / 1000.0, tk["end"] / 1000.0
        starts_word = raw.startswith(" ") or not words
        txt = raw.strip()
        if _PUNCT.match(txt) and words:
            words[-1]["text"] += txt
            words[-1]["end"] = max(words[-1]["end"], en)
        elif starts_word or words[-1]["seg"] != tk.get("seg"):
            words.append({"text": txt, "start": st, "end": en, "seg": tk.get("seg")})
        else:
            words[-1]["text"] += txt
            words[-1]["end"] = max(words[-1]["end"], en)
    # drop bracketed non-speech like [BLANK_AUDIO] / (music)
    words = [w for w in words if not re.fullmatch(r"[\[\(].*[\]\)][.,!?]*", w["text"])]
    # sanitize timings: monotonic, minimum length
    for i, w in enumerate(words):
        if i and w["start"] < words[i - 1]["start"]:
            w["start"] = words[i - 1]["start"]
        w["end"] = max(w["end"], w["start"] + 0.08)
    return words


def _ass_color(hexrgb: str, alpha: int = 0) -> str:
    h = hexrgb.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def _ts(t: float) -> str:
    t = max(0.0, t)
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def group_words(words: list[dict], per_line: int, max_gap: float) -> list[list[dict]]:
    groups, cur = [], []
    for w in words:
        if cur and (len(cur) >= per_line or w["start"] - cur[-1]["end"] > max_gap
                    or re.search(r"[.!?]$", cur[-1]["text"])):
            groups.append(cur)
            cur = []
        cur.append(w)
    if cur:
        groups.append(cur)
    return groups


def write_ass(words: list[dict], cfg: dict, w: int, h: int, total: float, path: Path) -> int:
    groups = group_words(words, cfg["words_per_line"], cfg["max_gap"])
    margin_v = int(round(h * (1 - cfg["position"]) - cfg["size"] / 2))
    hi = _ass_color(cfg["highlight"])
    pop = int(round(cfg["pop"] * 100))
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Word,{cfg['font']},{cfg['size']},{_ass_color(cfg['color'])},{hi},&H00000000,&H64000000,-1,0,0,0,100,100,2,0,1,{cfg['outline']},{cfg['shadow']},2,60,60,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    for gi, g in enumerate(groups):
        g_end = g[-1]["end"] + 0.25
        if gi + 1 < len(groups):
            g_end = min(g_end, groups[gi + 1][0]["start"])
        g_end = min(g_end, total)
        texts = [x["text"].upper() if cfg["uppercase"] else x["text"] for x in g]
        for i, wd in enumerate(g):
            st = wd["start"]
            en = g[i + 1]["start"] if i + 1 < len(g) else g_end
            if en <= st:
                continue
            parts = []
            for j, t in enumerate(texts):
                t = t.replace("{", "(").replace("}", ")")
                if j == i:
                    parts.append(f"{{\\c{hi}\\fscx{pop}\\fscy{pop}}}{t}{{\\r}}")
                else:
                    parts.append(t)
            lines.append(f"Dialogue: 0,{_ts(st)},{_ts(en)},Word,,0,0,0,,{' '.join(parts)}")
    path.write_text(head + "\n".join(lines) + "\n")
    return len(lines)
