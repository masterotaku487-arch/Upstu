"""Motor 3: falas e legendas. Faster-Whisper (opcional), SRT existente ou legenda embutida."""
import os, re, tempfile, json, urllib.parse, urllib.request
from .media import run

def parse_srt(text):
    out = []
    for blk in re.split(r"\n\s*\n", text.replace("\r", "").strip()):
        ln = blk.split("\n")
        m = next((re.match(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", x) for x in ln if "-->" in x), None)
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        body = " ".join(x for x in ln[ln.index(next(x for x in ln if "-->" in x)) + 1:]).strip()
        body = re.sub(r"<[^>]+>|\{[^}]*\}", "", body)
        if body:
            out.append({"start": g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000, "end": g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000, "text": body})
    return out

def from_srt(path):
    return parse_srt(open(path, encoding="utf-8", errors="ignore").read())

def embedded(path):
    tmp = os.path.join(tempfile.mkdtemp(), "e.srt")
    try:
        run(["ffmpeg", "-v", "error", "-y", "-i", path, "-map", "0:s:0", tmp])
        return from_srt(tmp)
    except Exception:
        return []

def whisper(path, lang=None, model="small", progress=None):
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise RuntimeError("faster-whisper não está instalado (pip install faster-whisper). Use --srt com uma legenda pronta.")
    m = WhisperModel(model, device="auto", compute_type="int8")
    segs, info = m.transcribe(path, language=lang, vad_filter=True)
    out = []
    for s in segs:
        out.append({"start": float(s.start), "end": float(s.end), "text": s.text.strip()})
        if progress and info.duration:
            progress(min(0.99, s.end / info.duration))
    return out, info.language

def translate_pt(segs, src, progress=None):
    """Usa LibreTranslate (LIBRETRANSLATE_URL) se definido; senão MyMemory (gratuito, com limite diário)."""
    base, cache = os.environ.get("LIBRETRANSLATE_URL"), {}
    for i, s in enumerate(segs):
        t = s["text"]
        if t in cache:
            s["text_pt"] = cache[t]; continue
        try:
            if base:
                req = urllib.request.Request(base.rstrip("/") + "/translate", method="POST", headers={"Content-Type": "application/json"},
                                             data=json.dumps({"q": t, "source": src or "auto", "target": "pt", "format": "text"}).encode())
                r = json.load(urllib.request.urlopen(req, timeout=20))["translatedText"]
            else:
                q = urllib.parse.urlencode({"q": t[:450], "langpair": f"{src or 'en'}|pt-BR"})
                r = json.load(urllib.request.urlopen("https://api.mymemory.translated.net/get?" + q, timeout=20))["responseData"]["translatedText"]
                if "MYMEMORY WARNING" in r.upper():
                    raise RuntimeError("limite diário do tradutor")
            cache[t] = s["text_pt"] = r
        except Exception as e:
            if progress:
                progress(i / max(1, len(segs)), f"Tradução parou: {e}")
            break
        if progress:
            progress(i / max(1, len(segs)), "Traduzindo")
    return segs
