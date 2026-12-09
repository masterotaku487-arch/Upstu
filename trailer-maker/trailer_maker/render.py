"""Motor 6: renderização (FFmpeg): cortes, legendas, transições, trilha e exportação."""
import os, shutil, tempfile, wave
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from .media import run, probe, need, caption_png, title_png, card_png, title_card_png
from . import engine

RES = {"720": (1280, 720), "1080": (1920, 1080), "4k": (3840, 2160)}

def _text(l, mode):
    pt, o = l.get("text_pt"), l["text"]
    return {"pt": pt or o, "orig": o, "both": f"{pt}  ·  {o}" if pt else o}.get(mode, "")

def _norm(src, info, c, i, W, H, mode, burn, tmp):
    d = c["end"] - c["start"]
    out = f"{tmp}/c{i:03d}.mp4"
    lines = [l for l in c.get("lines", []) if _text(l, mode)] if burn and mode != "none" else []
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{c['start']:.3f}", "-t", f"{d:.3f}", "-i", src]
    for k, l in enumerate(lines):
        p = f"{tmp}/s{i}_{k}.png"; caption_png(_text(l, mode), W, H, p); cmd += ["-i", p]
    a_in = 0
    if not info["audio"]:
        cmd += ["-f", "lavfi", "-t", f"{d:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]; a_in = 1 + len(lines)
    ch = [f"[0:v]scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps=30,format=yuv420p[v0]"]
    last = "v0"
    for k, l in enumerate(lines):
        ch.append(f"[{last}][{1 + k}:v]overlay=0:0:enable='between(t,{l['start']:.2f},{l['end']:.2f})'[v{k + 1}]"); last = f"v{k + 1}"
    ch.append(f"[{a_in}:a]aresample=48000,aformat=channel_layouts=stereo,afade=t=in:d=0.02,afade=t=out:st={max(0, d - .04):.3f}:d=0.04[a]")
    cmd += ["-filter_complex", ";".join(ch), "-map", f"[{last}]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
            "-r", "30", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-t", f"{d:.3f}", out]
    run(cmd)
    return out

def _dur(p):
    return probe(p)["duration"]

def synth_bed(L, events, path, sr=48000):
    """Trilha sintética (sem direitos autorais): drone, pulso, risers e impactos nos pontos de virada."""
    n = int(L * sr); t = np.arange(n) / sr; rng = np.random.default_rng(7)
    x = (.16 * np.sin(2 * np.pi * 55 * t) + .10 * np.sin(2 * np.pi * 55.4 * t)
         + .07 * np.sin(2 * np.pi * 82.4 * t) * (.6 + .4 * np.sin(2 * np.pi * .15 * t))) * (.5 + .5 * np.clip(t / L, 0, 1))
    def add(t0, sig):
        i = int(t0 * sr)
        if 0 <= i < n:
            m = min(len(sig), n - i); x[i:i + m] += sig[:m]
    ev = dict(events); end_action = ev.get("drama", ev.get("title", L))
    tau = np.arange(int(2 * sr)) / sr
    boom = .8 * np.sin(2 * np.pi * 46 * tau) * np.exp(-3.5 * tau) + .25 * rng.standard_normal(len(tau)) * np.exp(-9 * tau)
    kick = .5 * np.sin(2 * np.pi * 55 * tau[: int(.4 * sr)]) * np.exp(-9 * tau[: int(.4 * sr)])
    for k in ("action", "drama", "title"):
        if k in ev:
            add(ev[k], boom)
            rl = min(3.0, ev[k]); rt = np.arange(int(rl * sr)) / sr
            noise = np.convolve(rng.standard_normal(len(rt)), np.ones(24) / 24, "same")
            add(ev[k] - rl, .35 * noise * (rt / rl) ** 2)
    if "action" in ev:
        b = ev["action"]
        while b < end_action - .3:
            add(b, kick); b += .5
    x = x / (np.abs(x).max() + 1e-9) * .8
    st = (np.stack([x, np.roll(x, 24)], 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr); w.writeframes(st.tobytes())

def render_classic(plan, out, res="1080", subs="pt", music=None, music_vol=.5, burn=True, synth=True, progress=None):
    need("ffmpeg", "ffprobe")
    P = lambda v, m: progress and progress(v, m)
    W, H = RES[res]; src = plan["source"]; info = probe(src); tmp = tempfile.mkdtemp(prefix="trailer_")
    clips = plan["clips"]
    if not clips:
        raise RuntimeError("O plano não tem nenhum trecho.")
    files = []
    for i, c in enumerate(clips):
        P(.05 + .55 * i / len(clips), f"Cortando trecho {i + 1} de {len(clips)}")
        files.append(_norm(src, info, c, i, W, H, subs, burn, tmp))
    tt = plan["title"]; tf = f"{tmp}/title.mp4"; title_png(tt["text"] or "TRAILER", tt.get("tagline", ""), W, H, f"{tmp}/title.png")
    td = tt["duration"]
    run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", "30", "-t", f"{td}", "-i", f"{tmp}/title.png", "-f", "lavfi", "-t", f"{td}",
         "-i", "anullsrc=r=48000:cl=stereo", "-vf", f"fade=t=in:st=0:d=0.8,fade=t=out:st={td - .8:.2f}:d=0.8,format=yuv420p", "-c:v", "libx264",
         "-r", "30", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-shortest", tf])
    # grupos: seções ligadas por corte seco ficam juntas; as demais ganham transição
    G, events, timeline = [], [], []
    for c, f in zip(clips, files):
        sec, d = c["section"], c["end"] - c["start"]
        tr = plan["transitions"].get(sec, ["cut", 0])
        if G and (sec == G[-1]["sec"] or tr[0] == "cut"):
            g = G[-1]
        else:
            g = {"files": [], "tr": tr if G else None, "len": 0.0}; G.append(g)
        if sec != (G[-1].get("sec") if g["files"] else None) and sec in ("action", "drama"):
            events.append((sec, len(G) - 1, g["len"]))
        g["sec"] = sec; timeline.append((c, len(G) - 1, g["len"])); g["files"].append(f); g["len"] += d
    G.append({"files": [tf], "tr": plan.get("title_transition", ["fadeblack", .7]), "len": td, "sec": "title"})
    events.append(("title", len(G) - 1, 0.0))
    gf = []
    for gi, g in enumerate(G):
        if len(g["files"]) == 1:
            gf.append(g["files"][0]); continue
        lst = f"{tmp}/l{gi}.txt"; open(lst, "w").write("".join(f"file '{p}'\n" for p in g["files"]))
        o = f"{tmp}/g{gi}.mp4"; run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", o]); gf.append(o)
    P(.65, "Juntando com transições")
    durs = [_dur(p) for p in gf]
    start, acc = [0.0], durs[0]
    cmd, ch = ["ffmpeg", "-v", "error", "-y"], []
    for p in gf:
        cmd += ["-i", p]
    for i in range(len(gf)):
        ch.append(f"[{i}:v]settb=AVTB,fps=30,format=yuv420p[v{i}];[{i}:a]aresample=48000,aformat=channel_layouts=stereo[a{i}]")
    lv, la = "v0", "a0"
    for i in range(1, len(gf)):
        ty, d = G[i]["tr"]
        d = float(d)
        ch.append(f"[{lv}][v{i}]xfade=transition={ty}:duration={d}:offset={acc - d:.3f}[x{i}];[{la}][a{i}]acrossfade=d={d}[y{i}]")
        lv, la = f"x{i}", f"y{i}"; start.append(acc - d); acc += durs[i] - d
    joined = f"{tmp}/joined.mp4"
    cmd += ["-filter_complex", ";".join(ch), "-map", f"[{lv}]", "-map", f"[{la}]", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k", joined] if len(gf) > 1 else ["-c", "copy", joined]
    run(cmd)
    L = _dur(joined)
    ev = {}
    for k, gi, off in events:
        ev.setdefault(k, start[gi] + off)
    P(.85, "Misturando áudio")
    bed = None
    if music:
        bed = f"[1:a]atrim=0:{L:.2f},afade=t=out:st={max(0, L - 2.5):.2f}:d=2.5,volume={music_vol}[bed]"; ins = ["-stream_loop", "-1", "-i", music]
    elif synth:
        sp = f"{tmp}/bed.wav"; synth_bed(L, ev, sp); bed = f"[1:a]volume={music_vol}[bed]"; ins = ["-i", sp]
    if bed:
        fc = f"[0:a]asplit=2[f1][f2];{bed};[bed][f1]sidechaincompress=threshold=0.05:ratio=10:attack=15:release=350[bd];[f2][bd]amix=inputs=2:normalize=0:duration=first,loudnorm=I=-14:TP=-1.5:LRA=11[a]"
        run(["ffmpeg", "-v", "error", "-y", "-i", joined, *ins, "-filter_complex", fc, "-map", "0:v", "-map", "[a]", "-c:v", "copy",
             "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t", f"{L:.3f}", out])
    else:
        shutil.copy(joined, out)
    srt = os.path.splitext(out)[0] + ".srt"
    n = 0
    with open(srt, "w", encoding="utf-8") as f:
        for c, gi, off in timeline:
            for l in c.get("lines", []):
                tx = _text(l, subs if subs != "none" else "pt")
                if not tx:
                    continue
                n += 1; a = start[gi] + off + l["start"]; b = start[gi] + off + l["end"]
                ts = lambda s: f"{int(s // 3600):02d}:{int(s % 3600 // 60):02d}:{int(s % 60):02d},{int(s % 1 * 1000):03d}"
                f.write(f"{n}\n{ts(a)} --> {ts(b)}\n{tx}\n\n")
    shutil.rmtree(tmp, ignore_errors=True)
    P(1.0, "Trailer pronto")
    return {"video": out, "srt": srt if n else None, "duration": L}


# ------------------------------------------------------------------ modo cinematográfico
FPS = 30
GRADE = {"shonen": "eq=contrast=1.12:saturation=1.25:gamma=0.97", "suspense": "eq=contrast=1.10:saturation=0.88:brightness=-0.02",
         "epic": "eq=contrast=1.08:saturation=1.12"}
HERE = os.path.dirname(os.path.abspath(__file__))
SFX_DIR = os.environ.get("TRAILER_SFX", os.path.join(os.path.dirname(HERE), "assets", "sfx"))

def effective_schedule(plan):
    """O roteiro como vai ser renderizado: só os clipes marcados, com as durações reais (se você mudou algum início/fim)
    e os limites arredondados para quadros. Assim o som, os efeitos e os cortes continuam juntos."""
    sched, by = plan["schedule"], {c["slot"]: c for c in plan["clips"]}
    segs, t = [], 0.0
    for slot in sched["slots"]:
        c = None
        if slot["kind"] in ("clip", "stinger"):
            c = by.get(slot["i"])
            if not c:
                continue
            d = c["end"] - c["start"]
            d = slot["dur"] if abs(d - slot["dur"]) < .02 else max(.1, d)
        else:
            d = slot["dur"]
        segs.append({"slot": dict(slot), "clip": c, "dur": d, "t": t}); t += d
    bounds = [round(x["t"] * FPS) for x in segs] + [round(t * FPS)]
    for k in range(len(segs)):
        bounds[k + 1] = max(bounds[k + 1], bounds[k] + 1)
    for k, x in enumerate(segs):
        x["frames"] = bounds[k + 1] - bounds[k]; x["t"] = bounds[k] / FPS; x["dur"] = x["frames"] / FPS
        x["slot"].update(t=x["t"], dur=x["dur"])
    first = lambda act: next((x["t"] for x in segs if x["slot"]["act"] == act), None)
    sil = next((x for x in segs if x["slot"]["kind"] == "silence"), None)
    ti = next((x for x in segs if x["slot"]["kind"] == "title"), None)
    total = bounds[-1] / FPS
    eff = dict(sched, slots=[x["slot"] for x in segs], total=total,
               act_starts=[0.0, first(2) or sched["act_starts"][1], first(3) or sched["act_starts"][2]],
               body=sil["t"] if sil else total, title_t=ti["t"] if ti else total, title_dur=ti["dur"] if ti else sched["title_dur"])
    return segs, eff

def _letterbox(W, H):
    lh = int(round(W / 2.39 / 2)) * 2
    return lh, f"crop={W}:{lh}:0:{(H - lh) // 2},pad={W}:{H}:0:{(H - lh) // 2}:black"

def _seg_clip(src, info, x, W, H, mode, burn, tmp, letterbox, grade):
    c, slot, d = x["clip"], x["slot"], x["dur"]
    i = slot["i"]; out = f"{tmp}/s{i:03d}.mkv"
    lines = [l for l in c.get("lines", []) if _text(l, mode)] if burn and mode != "none" else []
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{c['start']:.3f}", "-t", f"{d:.3f}", "-i", src]
    for k, l in enumerate(lines):
        p = f"{tmp}/c{i}_{k}.png"; caption_png(_text(l, mode), W, H, p); cmd += ["-i", p]
    a_in = 0
    if not info["audio"]:
        cmd += ["-f", "lavfi", "-t", f"{d:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]; a_in = 1 + len(lines)
    z = {1: .05, 2: .04, 3: .08}.get(slot["act"], 0.0) if slot["kind"] == "clip" else 0.0
    f = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps={FPS}"
    if z:   # aproximação lenta (mais forte no clímax)
        f += (f",scale=w='trunc({W}*(1+{z}*t/{d:.3f})/2)*2':h='trunc({H}*(1+{z}*t/{d:.3f})/2)*2':eval=frame:flags=bicubic,crop={W}:{H}")
    if letterbox:
        f += "," + _letterbox(W, H)[1]
    f += "," + grade
    if slot.get("flash"):    # 2 quadros brancos que se dissolvem no corte
        f += f",fade=t=in:st=0:d={2 / FPS:.4f}:color=white"
    ch = [f"[0:v]{f},format=yuv420p[v0]"]; last = "v0"
    for k, l in enumerate(lines):
        ch.append(f"[{last}][{1 + k}:v]overlay=0:0:enable='between(t,{l['start']:.2f},{l['end']:.2f})'[v{k + 1}]"); last = f"v{k + 1}"
    vol = 1.0 if (lines or slot["kind"] == "stinger" or slot["role"] == "hook") else (0.3 if slot["act"] == 3 else 0.4)
    ch.append(f"[{a_in}:a]aresample=48000,aformat=channel_layouts=stereo,volume={vol},afade=t=in:d=0.01,afade=t=out:st={max(0, d - .02):.3f}:d=0.02[a]")
    cmd += ["-filter_complex", ";".join(ch), "-map", f"[{last}]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
            "-pix_fmt", "yuv420p", "-r", str(FPS), "-frames:v", str(x["frames"]), "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", "-t", f"{d:.3f}", out]
    run(cmd)
    return out

def _seg_still(png, x, W, H, tmp, zoom=.08):
    d, i = x["dur"], x["slot"]["i"]; out = f"{tmp}/s{i:03d}.mkv"
    vf = (f"scale=w='trunc({W}*(1+{zoom}*t/{d:.3f})/2)*2':h='trunc({H}*(1+{zoom}*t/{d:.3f})/2)*2':eval=frame:flags=bicubic,crop={W}:{H},"
          f"fade=t=in:st=0:d=0.12,fade=t=out:st={max(0, d - .15):.3f}:d=0.15,format=yuv420p")
    run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", str(FPS), "-t", f"{d:.3f}", "-i", png, "-f", "lavfi", "-t", f"{d:.3f}", "-i",
         "anullsrc=r=48000:cl=stereo", "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS),
         "-frames:v", str(x["frames"]), "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", "-t", f"{d:.3f}", out])
    return out

def _seg_black(x, W, H, tmp):
    d, i = x["dur"], x["slot"]["i"]; out = f"{tmp}/s{i:03d}.mkv"
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-t", f"{d:.3f}", "-i", f"color=c=black:s={W}x{H}:r={FPS}", "-f", "lavfi", "-t", f"{d:.3f}", "-i",
         "anullsrc=r=48000:cl=stereo", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS),
         "-frames:v", str(x["frames"]), "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", "-t", f"{d:.3f}", out])
    return out

def render_cinematic(plan, out, res="1080", subs="pt", music=None, music_vol=.5, burn=True, letterbox=False, sfx=1.0, progress=None):
    need("ffmpeg", "ffprobe")
    P = lambda v, m: progress and progress(v, m)
    W, H = RES[res]; src = plan["source"]; info = probe(src); tmp = tempfile.mkdtemp(prefix="trailer_")
    if not plan["clips"]:
        raise RuntimeError("O plano não tem nenhum trecho.")
    try:
        segs, eff = effective_schedule(plan)
        grade = GRADE.get(plan["style"], GRADE["epic"])
        texts, ci = plan.get("cards", []), 0
        tt = plan["title"]
        title_png_ = f"{tmp}/title.png"; title_card_png(tt["text"] or "TRAILER", tt.get("tagline", ""), W, H, title_png_)
        jobs = []
        for x in segs:
            k = x["slot"]["kind"]
            if k in ("clip", "stinger"):
                jobs.append(lambda x=x: _seg_clip(src, info, x, W, H, subs, burn, tmp, letterbox, grade))
            elif k == "card":
                txt = texts[ci] if ci < len(texts) else ""; ci += 1
                png = f"{tmp}/card{x['slot']['i']}.png"; card_png(txt, W, H, png)
                jobs.append(lambda x=x, png=png: _seg_still(png, x, W, H, tmp))
            elif k == "title":
                jobs.append(lambda x=x: _seg_still(title_png_, x, W, H, tmp, .06))
            else:
                jobs.append(lambda x=x: _seg_black(x, W, H, tmp))
        files, done = [None] * len(jobs), [0]
        P(.03, "Cortando os trechos")
        with ThreadPoolExecutor(max_workers=max(1, min(6, (os.cpu_count() or 2)))) as ex:
            futs = [ex.submit(j) for j in jobs]
            for n, f in enumerate(futs):
                files[n] = f.result(); done[0] += 1
                P(.03 + .6 * done[0] / len(jobs), f"Montando bloco {done[0]} de {len(jobs)}")
        lst = f"{tmp}/list.txt"; open(lst, "w").write("".join(f"file '{p}'\n" for p in files))
        joined = f"{tmp}/joined.mkv"
        run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", joined])
        P(.7, "Gerando trilha e efeitos (motor " + engine.backend() + ")")
        duck = []
        for x in segs:
            if x["clip"] and x["slot"]["kind"] == "clip":
                duck += [(x["t"] + l["start"], x["t"] + l["end"]) for l in x["clip"].get("lines", []) if l["end"] - l["start"] >= .3]
        mw = None
        if music:
            mw = f"{tmp}/music.wav"
            run(["ffmpeg", "-v", "error", "-y", "-i", music, "-vn", "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", mw])
        sfx_dir = engine.sfx_bank(SFX_DIR) if sfx > 0 else None
        score = engine.mix(eff, duck, f"{tmp}/score.wav", mw, sfx_dir, sfx, music_vol)
        P(.85, "Misturando o áudio")
        L = eff["total"]
        fc = ("[0:a]aresample=48000[c];[1:a]aresample=48000[m];[c][m]amix=inputs=2:normalize=0:duration=longest,"
              "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]")
        run(["ffmpeg", "-v", "error", "-y", "-i", joined, "-i", score, "-filter_complex", fc, "-map", "0:v", "-map", "[a]", "-c:v", "copy",
             "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", "-t", f"{L:.3f}", out])
        srt, n = os.path.splitext(out)[0] + ".srt", 0
        with open(srt, "w", encoding="utf-8") as f:
            for x in segs:
                if not x["clip"]:
                    continue
                for l in x["clip"].get("lines", []):
                    tx = _text(l, subs if subs != "none" else "pt")
                    if tx:
                        n += 1
                        ts = lambda s: f"{int(s // 3600):02d}:{int(s % 3600 // 60):02d}:{int(s % 60):02d},{int(s % 1 * 1000):03d}"
                        f.write(f"{n}\n{ts(x['t'] + l['start'])} --> {ts(x['t'] + l['end'])}\n{tx}\n\n")
        P(1.0, "Trailer pronto")
        return {"video": out, "srt": srt if n else None, "duration": L, "engine": engine.backend()}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

def render(plan, out, res="1080", subs="pt", music=None, music_vol=.5, burn=True, synth=True, progress=None, letterbox=False, sfx=1.0):
    """Renderiza o plano: cinematográfico (3 atos, cartelas, efeitos) ou o clássico, conforme `plan["mode"]`."""
    if plan.get("mode") == "cinematic":
        return render_cinematic(plan, out, res, subs, music, music_vol, burn, letterbox, sfx, progress)
    return render_classic(plan, out, res, subs, music, music_vol, burn, synth, progress)
