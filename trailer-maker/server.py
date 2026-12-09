#!/usr/bin/env python3
"""Servidor local do Trailer Maker: sobe o vídeo, analisa, mostra os planos para revisão e renderiza.
Uso:  python3 server.py [porta]   e abra http://127.0.0.1:8790   (escuta só neste computador)"""
import hashlib, json, os, subprocess, sys, threading, uuid, urllib.parse as up
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from trailer_maker.pipeline import analyze_file, music_beats
from trailer_maker import engine
from trailer_maker.plan import make_plans, clip_lines
from trailer_maker.render import render

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.abspath(os.environ.get("TRAILER_WORK", os.path.join(HERE, "trailer-work")))
D = {k: os.path.join(WORK, k) for k in ("uploads", "out", "cache", "thumbs")}
for d in D.values():
    os.makedirs(d, exist_ok=True)
JOBS = {}

def job(fn, *a):
    i = uuid.uuid4().hex[:8]; JOBS[i] = {"state": "running", "progress": 0, "msg": "Iniciando"}
    def go():
        try:
            JOBS[i].update(state="done", progress=1, result=fn(lambda v, m: JOBS[i].update(progress=round(v, 3), msg=m), *a))
        except Exception as e:
            JOBS[i].update(state="error", msg=str(e))
    threading.Thread(target=go, daemon=True).start()
    return i

up_path = lambda n: os.path.join(D["uploads"], os.path.basename(n))

class H(BaseHTTPRequestHandler):
    def send(s, code, body, ctype="application/json", extra=None):
        b = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        s.send_response(code); s.send_header("Content-Type", ctype); s.send_header("Content-Length", str(len(b)))
        for k, v in (extra or {}).items():
            s.send_header(k, v)
        s.end_headers(); s.wfile.write(b)
    def file(s, path, ctype):
        if not os.path.isfile(path):
            return s.send(404, {"erro": "não encontrado"})
        size, a, b = os.path.getsize(path), 0, os.path.getsize(path) - 1
        r = s.headers.get("Range")
        if r and r.startswith("bytes="):
            x, _, y = r[6:].partition("-"); a = int(x or 0); b = int(y) if y else b
        s.send_response(206 if r else 200); s.send_header("Content-Type", ctype); s.send_header("Accept-Ranges", "bytes")
        s.send_header("Content-Length", str(b - a + 1))
        if r:
            s.send_header("Content-Range", f"bytes {a}-{b}/{size}")
        s.end_headers()
        with open(path, "rb") as f:
            f.seek(a); left = b - a + 1
            while left > 0:
                c = f.read(min(1 << 20, left))
                if not c: break
                s.wfile.write(c); left -= len(c)
    def body(s):
        return json.loads(s.rfile.read(int(s.headers.get("Content-Length") or 0)) or b"{}")
    def do_GET(s):
        u = up.urlparse(s.path); q = dict(up.parse_qsl(u.query))
        if u.path == "/api/engine":
            return s.send(200, {"backend": engine.backend()})
        if u.path == "/":
            return s.file(os.path.join(HERE, "index.html"), "text/html; charset=utf-8")
        if u.path.startswith("/api/jobs/"):
            return s.send(200, JOBS.get(u.path[10:], {"state": "error", "msg": "tarefa desconhecida"}))
        if u.path.startswith("/files/"):
            kind, _, name = u.path[7:].partition("/")
            if kind in ("uploads", "out"):
                return s.file(os.path.join(D[kind], os.path.basename(up.unquote(name))), "video/mp4" if name.endswith(".mp4") else "application/octet-stream")
        if u.path == "/thumb":
            src, t = up_path(q["file"]), float(q.get("t", 0))
            out = os.path.join(D["thumbs"], hashlib.sha1(f"{src}{t:.1f}".encode()).hexdigest()[:14] + ".jpg")
            if not os.path.isfile(out):
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", src, "-frames:v", "1", "-vf", "scale=320:-1", out])
            return s.file(out, "image/jpeg")
        s.send(404, {"erro": "rota desconhecida"})
    def do_POST(s):
        u = up.urlparse(s.path); q = dict(up.parse_qsl(u.query))
        try:
            if u.path == "/api/upload":
                name = os.path.basename(q["name"]); left = int(s.headers.get("Content-Length") or 0)
                with open(up_path(name), "wb") as f:
                    while left > 0:
                        c = s.rfile.read(min(1 << 20, left))
                        if not c: break
                        f.write(c); left -= len(c)
                return s.send(200, {"file": name})
            b = s.body()
            if u.path == "/api/analyze":
                def fn(pr):
                    an = analyze_file(up_path(b["file"]), D["cache"], b.get("lang") or None, b.get("model", "small"),
                                      up_path(b["srt"]) if b.get("srt") else None, True, bool(b.get("translate")), pr)
                    return {"scenes": len(an["scenes"]), "falas": len(an["segments"]), "duracao": an["duration"]}
                return s.send(200, {"job": job(fn)})
            if u.path == "/api/plans":
                an = analyze_file(up_path(b["file"]), D["cache"], None, "small", None, False)
                bm = music_beats(up_path(b["music"])) if b.get("music") else None
                cards = [str(x) for x in b["cards"]] if isinstance(b.get("cards"), list) else None
                return s.send(200, {"engine": engine.backend(),
                                    "plans": make_plans(an, int(b.get("target", 60)), int(b.get("versions", 1)), b.get("style", "auto"),
                                                        b.get("title", ""), spoiler=float(b.get("spoiler", .12)), cards=cards,
                                                        stinger=bool(b.get("stinger", True)), beat_map=bm)})
            if u.path == "/api/render":
                plan = b["plan"]; plan["source"] = up_path(os.path.basename(plan["source"]))
                an = analyze_file(plan["source"], D["cache"], None, "small", None, False)
                for c in plan["clips"]:  # o usuário pode ter mudado os tempos: refaz as legendas de cada trecho
                    c["lines"] = clip_lines(an, c["start"], c["end"])
                res, subs = b.get("res", "720"), b.get("subs", "pt")
                out = os.path.join(D["out"], f"{os.path.splitext(os.path.basename(plan['source']))[0]}_v{plan['version']}_{plan['style']}_{res}_{uuid.uuid4().hex[:4]}.mp4")
                music = up_path(b["music"]) if b.get("music") else None
                def fn(pr):
                    r = render(plan, out, res, subs, music, float(b.get("music_vol", .5)), True, True, pr,
                               bool(b.get("letterbox")), float(b.get("sfx", 1.0)))
                    return {"video": "/files/out/" + os.path.basename(r["video"]), "srt": r["srt"] and "/files/out/" + os.path.basename(r["srt"]),
                            "duration": r["duration"], "engine": r.get("engine")}
                return s.send(200, {"job": job(fn)})
            s.send(404, {"erro": "rota desconhecida"})
        except Exception as e:
            s.send(500, {"erro": str(e)})
    def log_message(s, *a): pass

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8790
    print(f"Trailer Maker em http://127.0.0.1:{port}  (arquivos em {WORK})")
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
