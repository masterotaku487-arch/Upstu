"""FFmpeg/ffprobe, fontes e legendas em imagem."""
import glob, json, os, shutil, subprocess

def need(*names):
    miss = [n for n in names if not shutil.which(n)]
    if miss:
        raise RuntimeError("Não encontrei no PATH: " + ", ".join(miss) + ". Instale o FFmpeg.")

def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        msg = (r.stderr or r.stdout or "erro desconhecido").strip().splitlines()
        raise RuntimeError(f"{cmd[0]} falhou: {msg[-1][:300] if msg else ''}")
    return r

def probe(path):
    d = json.loads(run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", path]).stdout)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    if not v:
        raise RuntimeError("O arquivo não tem vídeo.")
    n, m = (v.get("avg_frame_rate") or "0/1").split("/")
    return {"duration": float(d["format"]["duration"]), "width": int(v["width"]), "height": int(v["height"]),
            "fps": (float(n) / float(m)) if float(m) else 0.0,
            "audio": any(s["codec_type"] == "audio" for s in d["streams"]),
            "subs": sum(1 for s in d["streams"] if s["codec_type"] == "subtitle")}

def _font_dirs():
    here = os.path.dirname(os.path.abspath(__file__))
    out = [os.environ.get("TRAILER_FONTS", ""), os.path.join(here, "fonts")]
    p = here
    for _ in range(6):
        p = os.path.dirname(p)
        out.append(os.path.join(p, "src", "crates", "concat-text", "fonts"))
    return [d for d in out if d and os.path.isdir(d)]

def font_path(kind, text=""):
    """kind: 'display' (Bebas Neue) ou 'body'. Texto com japonês/chinês/coreano usa a fonte CJK."""
    cjk = any(("\u3040" <= c <= "\u30ff") or ("\u3400" <= c <= "\u9fff") or ("\uac00" <= c <= "\ud7af") for c in text)
    names = (["NotoSansCJKsc-Concat.otf"] if cjk else []) + (["BebasNeue-Regular.ttf", "Anton-Regular.ttf"] if kind == "display"
             else ["Montserrat-ExtraBold.ttf", "Montserrat-Black.ttf", "Montserrat-Bold.ttf", "Anton-Regular.ttf"] if kind == "heavy"
             else ["Montserrat-Bold.ttf", "Inter-Bold.ttf", "HankenGrotesk-Bold.ttf"])
    for d in _font_dirs():
        for n in names:
            if os.path.isfile(os.path.join(d, n)):
                return os.path.join(d, n)
    return None

def _font(kind, size, text=""):
    from PIL import ImageFont
    p = font_path(kind, text)
    try:
        return ImageFont.truetype(p, size) if p else ImageFont.load_default(size)
    except Exception:
        return ImageFont.load_default(size)

def caption_png(text, w, h, out):
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    f = _font("body", max(18, int(h * 0.05)), text)
    words, lines, cur = text.split(), [], ""
    if len(words) <= 1:
        words = list(text)
    for wd in words:
        t = (cur + " " + wd).strip() if " " in text else cur + wd
        if d.textlength(t, font=f) > w * 0.8 and cur:
            lines.append(cur); cur = wd
        else:
            cur = t
    lines.append(cur)
    lh = int(f.size * 1.3); y = int(h * 0.90) - lh * len(lines)
    for ln in lines:
        d.text(((w - d.textlength(ln, font=f)) / 2, y), ln, font=f, fill=(255, 255, 255, 255), stroke_width=max(2, h // 300), stroke_fill=(0, 0, 0, 255))
        y += lh
    im.save(out)

def title_png(title, tagline, w, h, out):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (w, h), (7, 7, 9)); d = ImageDraw.Draw(im)
    f = _font("display", int(h * 0.16), title)
    while d.textlength(title, font=f) > w * 0.86 and f.size > 20:
        f = _font("display", int(f.size * 0.92), title)
    d.text(((w - d.textlength(title, font=f)) / 2, h * 0.40), title, font=f, fill=(255, 255, 255))
    d.rectangle([w * 0.44, h * 0.40 + f.size * 1.25, w * 0.56, h * 0.40 + f.size * 1.25 + max(3, h // 220)], fill=(232, 0, 28))
    if tagline:
        g = _font("body", int(h * 0.035), tagline)
        d.text(((w - d.textlength(tagline, font=g)) / 2, h * 0.40 + f.size * 1.5), tagline, font=g, fill=(170, 170, 180))
    im.save(out)

def _tracked_width(d, text, font, track):
    return sum(d.textlength(ch, font=font) + track for ch in text) - track

def _tracked(d, xy, text, font, track, fill):
    x, y = xy
    for ch in text:
        d.text((x, y), ch, font=font, fill=fill)
        x += d.textlength(ch, font=font) + track

def card_png(text, w, h, out, scale=1.25):
    """Cartela de trailer: fundo preto, fonte pesada sem serifa, branca, CAIXA ALTA e letras espaçadas.
    Sai maior que o quadro (scale) para a aproximação lenta do render ficar nítida."""
    from PIL import Image, ImageDraw
    W, H = int(w * scale), int(h * scale)
    im = Image.new("RGB", (W, H), (0, 0, 0)); d = ImageDraw.Draw(im)
    text = text.upper().strip()
    size = int(H * 0.075)
    while True:
        f = _font("heavy", size, text); track = size * 0.14
        words, lines, cur = text.split(), [], ""
        for wd in words or [text]:
            t = (cur + " " + wd).strip()
            if _tracked_width(d, t, f, track) > W * 0.78 and cur:
                lines.append(cur); cur = wd
            else:
                cur = t
        lines.append(cur)
        if max(_tracked_width(d, ln, f, track) for ln in lines) <= W * 0.86 or size < 14:
            break
        size = int(size * 0.9)
    lh = int(size * 1.35); y = (H - lh * len(lines)) / 2 + (lh - size) * 0.2
    for ln in lines:
        _tracked(d, ((W - _tracked_width(d, ln, f, track)) / 2, y), ln, f, track, (255, 255, 255))
        y += lh
    im.save(out)

def title_card_png(title, tagline, w, h, out, scale=1.25):
    """Cartão do título: preto, título em fonte de impacto, filete vermelho e frase de chamada."""
    from PIL import Image, ImageDraw
    W, H = int(w * scale), int(h * scale)
    im = Image.new("RGB", (W, H), (0, 0, 0)); d = ImageDraw.Draw(im)
    title = title.upper().strip() or "TRAILER"
    size = int(H * 0.20)
    while True:
        f = _font("display", size, title); track = size * 0.06
        if _tracked_width(d, title, f, track) <= W * 0.84 or size < 20:
            break
        size = int(size * 0.92)
    tw = _tracked_width(d, title, f, track); y = H * 0.38
    _tracked(d, ((W - tw) / 2, y), title, f, track, (255, 255, 255))
    ly = y + size * 1.22
    d.rectangle([W / 2 - tw * 0.12, ly, W / 2 + tw * 0.12, ly + max(3, H // 200)], fill=(232, 0, 28))
    if tagline:
        g = _font("heavy", int(H * 0.028), tagline); tt = _tracked_width(d, tagline.upper(), g, H * 0.008)
        _tracked(d, ((W - tt) / 2, ly + H * 0.035), tagline.upper(), g, H * 0.008, (170, 170, 180))
    im.save(out)
