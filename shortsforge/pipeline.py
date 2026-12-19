"""The render pipeline: normalise -> dead-air cut -> captions -> audio master -> reframe -> encode."""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

from . import captions, deadair, engine, reframe
from .recipe import PRESETS


def log(msg):
    print(f"[shortsforge] {msg}", flush=True)


def render(r: dict, keep_work: bool = True) -> dict:
    t0 = time.time()
    out0 = Path(r["outputs"][0]["path"])
    work = out0.parent / ".work" / r["name"]
    logs = work / "logs"
    work.mkdir(parents=True, exist_ok=True)
    fps = int(r["fps"])
    report: dict = {"name": r["name"], "engine": engine.ffmpeg_bin()}

    # ---------- 1. normalise inputs into one master ----------
    first_clip = next((i["clip"] for i in r["inputs"] if "clip" in i), None)
    if r["canvas"]:
        cw_, ch_ = r["canvas"]
    elif first_clip:
        vs = engine.video_stream(engine.probe(first_clip))
        cw_, ch_ = int(vs["width"]), int(vs["height"])
    else:
        cw_, ch_ = 1920, 1080
    cw_, ch_ = cw_ - cw_ % 2, ch_ - ch_ % 2
    fit = (f"scale={cw_}:{ch_}:force_original_aspect_ratio=decrease,"
           f"pad={cw_}:{ch_}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps},format=yuv420p")
    segs = []
    for k, item in enumerate(r["inputs"]):
        seg = work / f"seg_{k:03d}.mp4"
        if "clip" in item:
            info = engine.probe(item["clip"])
            args = ["-i", item["clip"]]
            if engine.has_audio(info):
                amap = ["-map", "0:a:0"]
            else:
                args += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
                amap = ["-map", "1:a", "-shortest"]
            args += ["-map", "0:v:0", *amap, "-vf", fit]
        else:
            d = float(item["duration"])
            args = ["-loop", "1", "-framerate", str(fps), "-t", f"{d}", "-i", item["image"],
                    "-f", "lavfi", "-t", f"{d}", "-i", "anullsrc=r=48000:cl=stereo",
                    "-map", "0:v", "-map", "1:a", "-vf", fit]
        args += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-g", str(fps),
                 "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", str(seg.with_suffix(".mov"))]
        engine.run(args, logs / f"normalise_{k:03d}.log", label=f"normalise input {k}")
        segs.append(seg.with_suffix(".mov"))
    master = work / "master.mov"
    if len(segs) == 1:
        shutil.copyfile(segs[0], master)
    else:
        lst = work / "concat.txt"
        lst.write_text("".join(f"file '{s}'\n" for s in segs))
        engine.run(["-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(master)],
                   logs / "concat.log", label="concat")
    if r["voiceover"]:
        vo_d = engine.duration(r["voiceover"])
        v_d = engine.duration(master)
        pad = max(0.0, vo_d - v_d)
        mv = work / "master_vo.mov"
        engine.run(["-i", str(master), "-i", r["voiceover"], "-map", "0:v", "-map", "1:a",
                    "-vf", f"tpad=stop_mode=clone:stop_duration={pad:.3f}", "-t", f"{vo_d:.3f}",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
                    "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", str(mv)],
                   logs / "voiceover.log", label="voiceover")
        master = mv
    src_dur = engine.duration(master)
    report["source_duration"] = round(src_dur, 3)
    log(f"master {cw_}x{ch_} {src_dur:.2f}s from {len(segs)} input(s)")

    # ---------- 2. dead-air cut ----------
    da = r["deadair"]
    xf = float(da["crossfade"]) if da["enabled"] else 0.0
    if da["enabled"]:
        sil = deadair.detect_silence(master, src_dur, da["noise_db"], da["min_silence"], logs / "silence.log")
        spans = deadair.keep_spans(sil, src_dur, da["pad"], fps, min_len=max(0.15, 3 * xf))
    else:
        sil, spans = [], [deadair.Span(0.0, round(src_dur * fps) / fps)]
    cut_dur = deadair.output_length(spans, xf)
    report["deadair"] = {"silences": len(sil), "spans": [[s.start, s.end] for s in spans],
                         "cut_duration": round(cut_dur, 3), "removed_s": round(src_dur - cut_dur, 3)}
    log(f"dead-air: kept {len(spans)} span(s), {src_dur:.2f}s -> {cut_dur:.2f}s")

    voice = work / "voice_cut.wav"
    engine.run(["-i", str(master), "-filter_complex", deadair.cut_graph("a", "0:a", spans, xf, "aout"),
                "-map", "[aout]", "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", str(voice)],
               logs / "cut_audio.log", label="cut audio")

    # ---------- 3. captions ----------
    pre = PRESETS[r["outputs"][0]["preset"]]
    OW, OH = pre["w"], pre["h"]
    ass = None
    cap = r["captions"]
    if cap["enabled"]:
        words = captions.transcribe_words(voice, cap["model"], cap["language"],
                                          work / "words.jsonl", logs / "whisper.log")
        (work / "words.json").write_text(json.dumps(words, indent=1))
        ass = work / "captions.ass"
        n_ev = captions.write_ass(words, cap, OW, OH, cut_dur, ass)
        report["captions"] = {"words": len(words), "events": n_ev,
                              "text": " ".join(w["text"] for w in words)}
        log(f"captions: {len(words)} words")

    # ---------- 4. audio master: music bed + loudnorm two-pass ----------
    mus = r["music"]
    ainputs = ["-i", str(voice)]
    if mus["path"]:
        fo = float(mus["fade_out"])
        ainputs += ["-stream_loop", "-1", "-i", mus["path"]]
        mix = (f"[1:a]aresample=48000,aformat=channel_layouts=stereo,volume={mus['volume']},"
               f"atrim=0:{cut_dur:.3f},afade=t=out:st={max(0, cut_dur - fo):.3f}:d={fo}[m];"
               f"[0:a][m]amix=inputs=2:duration=first:normalize=0[mx]")
    else:
        mix = "[0:a]anull[mx]"
    final_audio = work / "audio_master.wav"
    ln = r["loudness"]
    if ln["enabled"]:
        meas = engine.run([*ainputs, "-filter_complex",
                           mix + f";[mx]loudnorm=I={ln['target']}:TP={ln['true_peak']}:LRA={ln['lra']}:print_format=json[o]",
                           "-map", "[o]", "-f", "null", "-"], logs / "loudnorm_pass1.log", label="loudnorm measure")
        m = json.loads(re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", meas, re.S).group(0))
        lnf = (f"loudnorm=I={ln['target']}:TP={ln['true_peak']}:LRA={ln['lra']}"
               f":measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
               f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
        report["loudness_in"] = float(m["input_i"])
    else:
        lnf = "anull"
    engine.run([*ainputs, "-filter_complex", mix + f";[mx]{lnf},aresample=48000[o]", "-map", "[o]",
                "-c:a", "pcm_s16le", "-ac", "2", str(final_audio)], logs / "audio_master.log", label="audio master")

    # ---------- 5. reframe ----------
    rf = r["reframe"]
    cropw, croph, axis = reframe.crop_box(cw_, ch_, OW, OH)
    mode = rf["mode"]
    cmd_file = None
    x0 = (cw_ - cropw) // 2
    y0 = (ch_ - croph) // 2
    if mode in ("auto", "track"):
        hits, samples = reframe.detect_faces(master, rf["face_model"], rf["sample_fps"])
        ratio = len(hits) / max(1, samples)
        report["reframe"] = {"face_samples": len(hits), "samples": samples, "face_ratio": round(ratio, 3)}
        if mode == "track" or ratio >= rf["min_face_ratio"]:
            src_len, crop_len = (cw_, cropw) if axis == "x" else (ch_, croph)
            t_out, offs = reframe.track_path(hits, spans, xf, cut_dur, fps, src_len, crop_len,
                                             rf["smoothing"], rf["deadzone"], axis)
            cmd_file = work / "crop.cmd"
            n = reframe.write_sendcmd(t_out, offs, axis, cmd_file)
            if axis == "x":
                x0 = int(offs[0])
            else:
                y0 = int(offs[0])
            mode = "track"
            report["reframe"]["offset_range"] = [int(offs.min()), int(offs.max())]
            report["reframe"]["commands"] = n
        else:
            mode = "center"
    report.setdefault("reframe", {})["mode"] = mode
    report["reframe"]["crop"] = [cropw, croph]
    log(f"reframe: {mode} crop {cropw}x{croph} from {cw_}x{ch_}")

    # ---------- 6. final encode per distinct preset ----------
    done: dict[str, Path] = {}
    report["outputs"] = []
    for o in r["outputs"]:
        p = PRESETS[o["preset"]]
        key = json.dumps(p, sort_keys=True)
        dst = Path(o["path"])
        dst.parent.mkdir(parents=True, exist_ok=True)
        if key in done:
            shutil.copyfile(done[key], dst)
        else:
            vchain = deadair.cut_graph("v", "0:v", spans, xf, "vc", fps)
            post = []
            if mode != "none":
                if cmd_file:
                    post.append(f"sendcmd=f={engine.fesc(cmd_file)}")
                post.append(f"crop@rf=w={cropw}:h={croph}:x={x0}:y={y0}:exact=1")
            post.append(f"scale={p['w']}:{p['h']}:force_original_aspect_ratio=decrease:flags=lanczos")
            post.append(f"pad={p['w']}:{p['h']}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={p['fps']}")
            if ass:
                post.append(f"subtitles={engine.fesc(ass)}")
            post.append("format=yuv420p")
            graph = vchain + ";[vc]" + ",".join(post) + "[vout]"
            engine.run(["-i", str(master), "-i", str(final_audio), "-filter_complex", graph,
                        "-map", "[vout]", "-map", "1:a",
                        "-c:v", "libx264", "-preset", p["preset"], "-crf", str(p["crf"]),
                        "-profile:v", "high", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", p["abr"], "-ar", "48000",
                        "-movflags", "+faststart", "-shortest", str(dst)],
                       logs / f"encode_{o['preset']}.log", label=f"encode {o['preset']}")
            done[key] = dst
        od = engine.duration(dst)
        ok = abs(od - cut_dur) <= max(0.15, 2.0 / fps)
        if od > p["max_s"]:
            log(f"warning: {dst.name} is {od:.1f}s, over the {o['preset']} limit of {p['max_s']}s")
        report["outputs"].append({"preset": o["preset"], "path": str(dst), "duration": round(od, 3),
                                  "expected": round(cut_dur, 3), "duration_ok": ok})
        log(f"wrote {dst} ({od:.2f}s, expected {cut_dur:.2f}s, {'OK' if ok else 'MISMATCH'})")

    report["seconds"] = round(time.time() - t0, 1)
    (work / "report.json").write_text(json.dumps(report, indent=2))
    if not keep_work:
        for f in work.glob("seg_*"):
            f.unlink()
    return report
