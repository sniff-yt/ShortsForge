"""Dead-air removal: silencedetect -> keep spans -> trim + tiny crossfade chain.

The same span list drives the audio and the video graph, and every boundary is
snapped to the frame grid, so both chains come out the same length.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import engine


@dataclass
class Span:
    start: float
    end: float

    @property
    def length(self) -> float:
        return self.end - self.start


def detect_silence(media: Path, dur: float, noise_db: float, min_silence: float, log: Path):
    out = engine.run(["-i", str(media), "-vn", "-af",
                      f"silencedetect=noise={noise_db}dB:d={min_silence}", "-f", "null", "-"],
                     log, label="silencedetect")
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", out)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", out)]
    sil = []
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else dur          # trailing silence runs to EOF
        sil.append((max(0.0, s), min(dur, e)))
    return sil


def keep_spans(silences, dur: float, pad: float, fps: int, min_len: float) -> list[Span]:
    speech, cur = [], 0.0
    for s, e in silences:
        if s > cur:
            speech.append([cur, s])
        cur = max(cur, e)
    if cur < dur:
        speech.append([cur, dur])
    # pad, clamp, merge overlaps
    padded = []
    for s, e in speech:
        s, e = max(0.0, s - pad), min(dur, e + pad)
        if padded and s <= padded[-1][1]:
            padded[-1][1] = max(padded[-1][1], e)
        else:
            padded.append([s, e])
    snap = lambda t: round(t * fps) / fps
    spans = [Span(snap(s), snap(e)) for s, e in padded]
    spans = [sp for sp in spans if sp.length >= min_len]
    return spans or [Span(0.0, snap(dur))]


def output_length(spans: list[Span], xf: float) -> float:
    return sum(s.length for s in spans) - xf * max(0, len(spans) - 1)


def cut_graph(kind: str, src: str, spans: list[Span], xf: float, out: str, fps: int = 30) -> str:
    """Filtergraph text that trims `src` to `spans` and joins them into label `out`.
    kind 'v' uses trim+xfade, 'a' uses atrim+acrossfade."""
    trim = "trim" if kind == "v" else "atrim"
    # xfade needs an explicit constant frame rate after split/trim
    pts = f"setpts=PTS-STARTPTS,fps={fps}" if kind == "v" else "asetpts=PTS-STARTPTS"
    n = len(spans)
    parts = []
    split = "split" if kind == "v" else "asplit"
    if n == 1:
        s = spans[0]
        return f"[{src}]{trim}=start={s.start:.4f}:end={s.end:.4f},{pts}[{out}]"
    labels = [f"{kind}s{i}" for i in range(n)]
    parts.append(f"[{src}]{split}={n}" + "".join(f"[{kind}in{i}]" for i in range(n)))
    for i, s in enumerate(spans):
        parts.append(f"[{kind}in{i}]{trim}=start={s.start:.4f}:end={s.end:.4f},{pts}[{labels[i]}]")
    if xf <= 0:
        parts.append("".join(f"[{l}]" for l in labels) +
                     f"concat=n={n}:v={1 if kind == 'v' else 0}:a={1 if kind == 'a' else 0}[{out}]")
        return ";".join(parts)
    prev, cum = labels[0], spans[0].length
    for i in range(1, n):
        lab = out if i == n - 1 else f"{kind}x{i}"
        if kind == "v":
            parts.append(f"[{prev}][{labels[i]}]xfade=transition=fade:duration={xf:.4f}:offset={cum - xf:.4f}[{lab}]")
        else:
            parts.append(f"[{prev}][{labels[i]}]acrossfade=d={xf:.4f}:c1=tri:c2=tri[{lab}]")
        cum += spans[i].length - xf
        prev = lab
    return ";".join(parts)


def map_time(t: float, spans: list[Span], xf: float) -> float | None:
    """Source-timeline time -> cut-timeline time (None if t was cut away)."""
    off = 0.0
    for i, s in enumerate(spans):
        if s.start <= t <= s.end:
            return off + (t - s.start)
        off += s.length - xf
    return None
