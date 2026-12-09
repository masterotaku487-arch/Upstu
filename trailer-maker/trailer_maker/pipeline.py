"""Orquestra os seis motores. Usado pela linha de comando e pelo servidor."""
import hashlib, json, os
from .analyze import analyze, apply_transcript, VERSION
from .plan import make_plans
from .render import render
from . import transcribe, engine

def _key(path):
    st = os.stat(path)
    return hashlib.sha1(f"{os.path.abspath(path)}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()[:12]

def analyze_file(path, workdir, lang=None, model="small", srt=None, use_whisper=True, translate=False, progress=None):
    """Analisa (com cache) e prepara as falas: --srt > legenda embutida > Whisper."""
    os.makedirs(workdir, exist_ok=True)
    cache = os.path.join(workdir, f"analysis-{_key(path)}.json")
    P = lambda v, m: progress and progress(v, m)
    an = json.load(open(cache, encoding="utf-8")) if os.path.isfile(cache) else None
    if an is None or an.get("version") != VERSION:   # cache de uma versão antiga: refaz com movimento, rostos e contraste
        an = analyze(path, lambda v, m: P(v * .6, m))
    if not an["segments"]:
        segs, src = [], lang
        if srt:
            segs = transcribe.from_srt(srt)
        if not segs and an["info"]["subs"]:
            P(.62, "Lendo a legenda embutida"); segs = transcribe.embedded(path)
        if not segs and use_whisper:
            P(.64, "Transcrevendo (Whisper)")
            try:
                segs, src = transcribe.whisper(path, lang, model, lambda v: P(.64 + v * .25, "Transcrevendo (Whisper)"))
            except RuntimeError as e:
                P(.9, str(e))
        if segs and translate and src != "pt":
            P(.9, "Traduzindo para português"); transcribe.translate_pt(segs, src)
        apply_transcript(an, segs)
    json.dump(an, open(cache, "w", encoding="utf-8"))
    P(1.0, "Análise pronta")
    return an

def music_beats(music):
    """Batidas e drop da música (motor Rust, ou Python se o binário não existe). None sem música."""
    return engine.beats(music) if music else None

def make_all(path, outdir, target=60, versions=1, style="auto", title="", res="1080", subs="pt", music=None, music_vol=.5,
             lang=None, model="small", srt=None, translate=False, spoiler=.12, burn=True, review_only=False, progress=None,
             cards=None, stinger=True, letterbox=False, sfx=1.0):
    an = analyze_file(path, os.path.join(outdir, ".cache"), lang, model, srt, True, translate, lambda v, m: progress and progress(v * .4, m))
    plans = make_plans(an, target, versions, style, title or os.path.splitext(os.path.basename(path))[0].upper(), spoiler=spoiler,
                       cards=cards, stinger=stinger, beat_map=music_beats(music))
    base = os.path.splitext(os.path.basename(path))[0]
    results = []
    for p in plans:
        pj = os.path.join(outdir, f"{base}_v{p['version']}.plan.json")
        json.dump(p, open(pj, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        r = {"plan": pj, "style": p["style"], "clips": len(p["clips"])}
        if not review_only:
            off = .4 + .6 * (p["version"] - 1) / len(plans)
            r.update(render(p, os.path.join(outdir, f"{base}_v{p['version']}_{p['style']}_{res}.mp4"), res, subs, music, music_vol, burn,
                            True, lambda v, m: progress and progress(off + v * .6 / len(plans), m), letterbox, sfx))
        results.append(r)
    return results
