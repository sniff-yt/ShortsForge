"""16:9 -> 9:16 reframe: centre crop, or a face-tracked crop path driven into ffmpeg via sendcmd."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .deadair import Span, map_time


def crop_box(src_w: int, src_h: int, out_w: int, out_h: int):
    """Largest out_w:out_h window in the source. Returns (cw, ch, axis) axis='x' if we pan horizontally."""
    target = out_w / out_h
    if src_w / src_h > target:
        ch = src_h - (src_h % 2)
        cw = int(round(ch * target / 2) * 2)
        return cw, ch, "x"
    cw = src_w - (src_w % 2)
    ch = int(round(cw / target / 2) * 2)
    return cw, ch, "y"


def detect_faces(video: Path, model: str, sample_fps: float):
    """Sample the video, return [(t, centre_x, centre_y, face_w)] for the biggest face per sample, and #samples."""
    import cv2
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    step = max(1, int(round(fps / sample_fps)))
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    scale = min(1.0, 640.0 / W)
    dw, dh = int(W * scale), int(H * scale)
    det = cv2.FaceDetectorYN.create(model, "", (dw, dh), 0.7, 0.3, 50)
    hits, samples, idx = [], 0, 0
    while True:
        ok = cap.grab()
        if not ok:
            break
        if idx % step == 0:
            ok, frame = cap.retrieve()
            if ok:
                samples += 1
                small = cv2.resize(frame, (dw, dh))
                _, faces = det.detect(small)
                if faces is not None and len(faces):
                    f = max(faces, key=lambda r: r[2] * r[3])
                    cx = (f[0] + f[2] / 2) / scale
                    cy = (f[1] + f[3] / 2) / scale
                    hits.append((idx / fps, float(cx), float(cy), float(f[2] / scale)))
        idx += 1
    cap.release()
    return hits, samples


def track_path(hits, spans: list[Span], xf: float, total: float, fps: int,
               src_len: int, crop_len: int, smoothing: float, deadzone: float, axis: str):
    """Per-output-frame crop offset along `axis`, on the cut timeline."""
    n = int(np.ceil(total * fps)) + 1
    t_out = np.arange(n) / fps
    pts = []
    for t, cx, cy, _ in hits:
        tc = map_time(t, spans, xf)
        if tc is not None:
            pts.append((tc, cx if axis == "x" else cy))
    centre = src_len / 2
    if not pts:
        target = np.full(n, centre)
    else:
        pts.sort()
        tt = np.array([p[0] for p in pts]); cc = np.array([p[1] for p in pts])
        # hold-last between detections; before the first face stay centred
        target = np.empty(n)
        j = -1
        for i, t in enumerate(t_out):
            while j + 1 < len(tt) and tt[j + 1] <= t:
                j += 1
            target[i] = centre if j < 0 else cc[j]
    # dead-zone: ignore wobble smaller than deadzone*crop
    held = target.copy()
    dz = deadzone * crop_len
    for i in range(1, n):
        held[i] = held[i - 1] if abs(target[i] - held[i - 1]) < dz else target[i]
    # zero-phase exponential smoothing (forward + backward) per frame
    a = smoothing ** (30.0 / fps)
    fwd = held.copy()
    for i in range(1, n):
        fwd[i] = a * fwd[i - 1] + (1 - a) * held[i]
    bwd = fwd.copy()
    for i in range(n - 2, -1, -1):
        bwd[i] = a * bwd[i + 1] + (1 - a) * fwd[i]
    off = np.clip(bwd - crop_len / 2, 0, src_len - crop_len)
    return t_out, np.round(off).astype(int)


def write_sendcmd(t_out, offsets, axis: str, path: Path, target: str = "crop@rf") -> int:
    lines, last = [], None
    for t, o in zip(t_out, offsets):
        if o != last:
            lines.append(f"{t:.4f} {target} {axis} {o};")
            last = o
    path.write_text("\n".join(lines) + "\n")
    return len(lines)
