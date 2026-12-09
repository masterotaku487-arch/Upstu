"""Ponte para o motor Rust (`trailer-engine`, do crate capcraft-trailer do Upstu).

Se o binário existir, batidas, roteiro em 3 atos, efeitos sonoros e mixagem rodam em Rust. Se não existir, o mesmo
trabalho roda em Python (fallback.py), com os mesmos números, só mais devagar. `TRAILER_ENGINE` escolhe:
  python          força o fallback
  /caminho/bin    usa esse binário
"""
import json, os, shutil, subprocess, sys, tempfile
from . import fallback

HERE = os.path.dirname(os.path.abspath(__file__))
_EXE = "trailer-engine.exe" if os.name == "nt" else "trailer-engine"
_cache = {}

def binary():
    """Caminho do binário Rust, ou None."""
    env = os.environ.get("TRAILER_ENGINE", "")
    if env.lower() == "python":
        return None
    if "bin" in _cache and not env:
        return _cache["bin"]
    cand = [env] if env else []
    cand += [os.path.join(HERE, "bin", _EXE)]
    p = HERE
    for _ in range(5):
        p = os.path.dirname(p)
        for prof in ("release", "debug"):
            cand.append(os.path.join(p, "src", "target", prof, _EXE))
            cand.append(os.path.join(p, "target", prof, _EXE))
    cand.append(shutil.which("trailer-engine") or "")
    found = next((c for c in cand if c and os.path.isfile(c) and os.access(c, os.X_OK)), None)
    _cache["bin"] = found
    return found

def backend():
    return "rust" if binary() else "python"

def _run(*args):
    r = subprocess.run([binary(), *map(str, args)], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError((r.stderr or "trailer-engine falhou").strip().splitlines()[-1])
    return r.stdout

def _tmp_json(obj, d):
    p = os.path.join(d, f"j{len(os.listdir(d))}.json")
    json.dump(obj, open(p, "w"))
    return p

def extract_wav(media, out, rate=22050, start=None, duration=None):
    """Áudio mono em WAV (FFmpeg), para a análise de batidas."""
    cmd = ["ffmpeg", "-v", "error", "-y"]
    if start is not None:
        cmd += ["-ss", f"{start}"]
    if duration is not None:
        cmd += ["-t", f"{duration}"]
    cmd += ["-i", media, "-vn", "-ac", "1", "-ar", str(rate), "-c:a", "pcm_s16le", out]
    subprocess.run(cmd, check=True, capture_output=True)
    return out

def beats(media, workdir=None):
    """Mapa de batidas de um arquivo de áudio ou vídeo: andamento, grade, golpes e o drop."""
    d = tempfile.mkdtemp(prefix="te_", dir=workdir)
    try:
        wav = extract_wav(media, os.path.join(d, "m.wav"))
        if binary():
            return json.loads(_run("beats", wav))
        a, sr = fallback.read_wav(wav)
        return fallback.analyze_beats(a[:, 0], sr)
    finally:
        shutil.rmtree(d, ignore_errors=True)

def grid(bpm, duration, offset=0.0):
    return json.loads(_run("grid", "--bpm", bpm, "--duration", duration, "--offset", offset)) if binary() \
        else fallback.synthetic(bpm, duration, offset)

def schedule(target, style="epic", cards=3, stinger=True, beat_map=None, bpm=120.0):
    """Roteiro em 3 atos: lista de blocos de tempo (clipe, cartela, silêncio, título, preto, stinger)."""
    style = fallback.parse_style(style)
    if not binary():
        return fallback.build_schedule(float(target), style, int(cards), bool(stinger), beat_map or fallback.synthetic(bpm, target + 5))
    d = tempfile.mkdtemp(prefix="te_")
    try:
        a = ["schedule", "--target", target, "--style", style, "--cards", cards, "--bpm", bpm]
        if not stinger:
            a.append("--no-stinger")
        if beat_map:
            a += ["--beats", _tmp_json(beat_map, d)]
        return json.loads(_run(*a))
    finally:
        shutil.rmtree(d, ignore_errors=True)

def sfx_bank(directory):
    """Garante boom/riser/whoosh/hit.wav na pasta (sem sobrescrever os que você trocou)."""
    names = ("boom", "riser", "whoosh", "hit")
    if all(os.path.isfile(os.path.join(directory, f"{n}.wav")) for n in names):
        return directory
    if binary():
        tmp = tempfile.mkdtemp(prefix="te_sfx_")
        _run("sfx", tmp)
        os.makedirs(directory, exist_ok=True)
        for n in names:
            dst = os.path.join(directory, f"{n}.wav")
            if not os.path.isfile(dst):
                shutil.move(os.path.join(tmp, f"{n}.wav"), dst)
        shutil.rmtree(tmp, ignore_errors=True)
    else:
        os.makedirs(directory, exist_ok=True)
        for n, f in fallback.SFX.items():
            dst = os.path.join(directory, f"{n}.wav")
            if not os.path.isfile(dst):
                fallback.write_wav(dst, f())
    return directory

def mix(sched, duck, out_wav, music_wav=None, sfx_dir=None, intensity=1.0, music_vol=0.8):
    """Trilha (música ou base sintética) com ducking, silêncio e efeitos. Não inclui o som dos clipes."""
    if binary():
        d = tempfile.mkdtemp(prefix="te_")
        try:
            a = ["mix", "--schedule", _tmp_json(sched, d), "--duck", _tmp_json([list(x) for x in duck], d), "--intensity", intensity,
                 "--music-vol", music_vol, "-o", out_wav]
            if music_wav:
                a += ["--music", music_wav]
            if sfx_dir:
                a += ["--sfx", sfx_dir]
            _run(*a)
        finally:
            shutil.rmtree(d, ignore_errors=True)
    else:
        fallback.write_wav(out_wav, fallback.render_mix(sched, [tuple(x) for x in duck], music_wav, sfx_dir, intensity, music_vol))
    return out_wav
