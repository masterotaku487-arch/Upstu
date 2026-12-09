"""Teste de fumaça: gera um vídeo sintético e percorre CLI, revisão do plano e API do servidor.
Uso:  python3 tests/smoke_test.py      (precisa de ffmpeg, numpy, opencv-python-headless e pillow)"""
import json, os, subprocess, sys, tempfile, threading, time, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT); sys.path.insert(0, HERE)
from make_sample import make
from trailer_maker.media import probe

def check(cond, msg):
    print(("OK   " if cond else "FALHA"), msg)
    if not cond:
        sys.exit(1)

def fake_analysis(n=240, D=1800.0, seed=3):
    """Vídeo simulado de 30 min com 240 cenas (como um episódio de anime), para testar o planejador onde há material de sobra."""
    import random
    r = random.Random(seed); sc = []
    for i in range(n):
        a = D / n * i; sig = [r.random() for _ in range(48)]
        s = {"id": i, "start": round(a, 2), "end": round(a + D / n, 2), "dur": round(D / n, 2), "luma": .3 + .4 * r.random(), "sig": sig,
             "scores": {k: round(r.random(), 3) for k in ("visual", "action", "audio", "dialogue", "emotion")}, "best_seg": None}
        if r.random() < .4:
            s["best_seg"] = {"start": a + 5, "end": a + 8, "text": "fala"}; s["scores"]["dialogue"] = round(.5 + .5 * r.random(), 3)
        sc.append(s)
    return {"source": "x.mkv", "duration": D, "fps": 4, "diff": [r.random() * .2 for _ in range(int(D * 4))], "scenes": sc,
            "segments": [s["best_seg"] for s in sc if s["best_seg"]]}

def planner_tests():
    from trailer_maker.plan import make_plans
    an = fake_analysis()
    for k in an["scenes"]:
        k["punch"], k["best_punch"] = k["scores"]["dialogue"] * .8, k["best_seg"]
    # estilos clássicos (o que já existia)
    for tgt in (30, 60, 90, 120):
        for st in ("balanced", "action", "drama", "mystery"):
            p = make_plans(an, tgt, 1, st, "T")[0]
            check(abs(p["duration"] - tgt) <= max(3, tgt * .06), f"clássico {st} {tgt} s: {p['duration']} s")
    secs = [c["section"] for c in make_plans(an, 60, 1, "balanced", "T")[0]["clips"]]
    order = ["mystery", "hook", "build", "action", "drama"]
    check(secs == sorted(secs, key=order.index), "ordem do arco clássico: mistério, gancho, construção, ação, drama")
    # cinematográfico: 3 atos
    for tgt in (30, 60, 90, 120):
        ps = make_plans(an, tgt, 3, "auto", "T")
        check({p["style"] for p in ps} == {"epic", "shonen", "suspense"}, "auto alterna epic/shonen/suspense")
        for p in ps:
            check(p["mode"] == "cinematic" and abs(p["duration"] - tgt) <= .1, f"cinematográfico alvo {tgt} s, {p['style']}: {p['duration']} s, {len(p['clips'])} trechos")
            check(max(c["end"] for c in p["clips"]) <= an["duration"] * .88 + .1, "  sem spoiler do final")
            sl = p["schedule"]["slots"]
            check(all(abs(b["t"] - (a["t"] + a["dur"])) < 1e-6 for a, b in zip(sl, sl[1:])), "  blocos sem buracos")
            check([x["kind"] for x in sl[-4:]] == ["silence", "title", "black", "stinger"] or tgt < 25, "  silêncio, título, preto e stinger no fim")
            by_scene = {}
            for c in p["clips"]:
                by_scene.setdefault(c["scene"], []).append((c["start"], c["end"]))
            ok = all(b[0] >= a[1] - 1e-6 for v in by_scene.values() for a, b in zip(sorted(v), sorted(v)[1:]))
            check(ok, "  nenhum trecho repetido por cima de outro")
            avg = lambda act: (lambda d: sum(d) / len(d))([x["dur"] for x in sl if x["act"] == act and x["kind"] == "clip"])
            check(avg(1) > avg(2) > avg(3), f"  cortes aceleram: ato 1 {avg(1):.2f} s > ato 2 {avg(2):.2f} s > ato 3 {avg(3):.2f} s")
        if tgt <= 60:
            a, b = [{c["scene"] for c in ps[i]["clips"]} for i in (0, 1)]
            check(len(a & b) / len(a) < .5, f"  versões 1 e 2 dividem só {len(a & b)} de {len(a)} cenas")

def engine_tests():
    """O motor Rust (se existir) e o fallback em Python têm que dar o mesmo roteiro e o mesmo andamento."""
    import numpy as np
    from trailer_maker import engine, fallback
    exe = engine.binary()
    if not exe:
        print("AVISO: binário Rust não encontrado, só o fallback Python foi testado (cargo build --release -p capcraft-trailer)")
    rate, n = 22050, 22050 * 20
    x = np.zeros(n, np.float32); rng = np.random.default_rng(1); t = 0.3
    while t < 20:
        a, L = int(t * rate), int(.05 * rate); x[a:a + L] = rng.uniform(-1, 1, L) * np.exp(-np.arange(L) / (.01 * rate)) * .8; t += .5
    m = fallback.analyze_beats(x, rate)
    check(abs(m["tempo"] - 120) < 1.5 and len(m["onsets"]) >= 35, f"batidas (Python): {m['tempo']:.1f} BPM, {len(m['onsets'])} golpes")
    if exe:
        tmp = tempfile.mkdtemp(prefix="tm_eng_"); wav = os.path.join(tmp, "c.wav")
        fallback.write_wav(wav, np.stack([x, x], 1), rate)
        r = json.loads(subprocess.run([exe, "beats", wav], capture_output=True, text=True, check=True).stdout)
        check(abs(r["tempo"] - 120) < 1.5 and abs(r["offset"] - m["offset"]) < .02, f"batidas (Rust): {r['tempo']:.1f} BPM, início {r['offset']:.3f} s = Python {m['offset']:.3f} s")
        for style in ("shonen", "suspense", "epic"):
            for tgt in (30, 60, 120):
                for cards in (0, 2, 3):
                    bm = fallback.synthetic(128, tgt + 5, .1)
                    py = fallback.build_schedule(tgt, style, cards, True, bm)
                    rs = json.loads(subprocess.run([exe, "schedule", "--target", str(tgt), "--style", style, "--cards", str(cards), "--beats", _w(tmp, bm)],
                                                   capture_output=True, text=True, check=True).stdout)
                    same = len(py["slots"]) == len(rs["slots"]) and all(a["kind"] == b["kind"] and a["role"] == b["role"] and abs(a["t"] - b["t"]) < 1e-6 and abs(a["dur"] - b["dur"]) < 1e-6
                                                                      for a, b in zip(py["slots"], rs["slots"]))
                    if not same:
                        check(False, f"roteiro Rust = Python ({style}, {tgt} s, {cards} cartelas)")
        check(True, "roteiro Rust = roteiro Python em 27 combinações")

def _w(tmp, obj):
    p = os.path.join(tmp, f"b{len(os.listdir(tmp))}.json"); json.dump(obj, open(p, "w")); return p

def audio_rms(path, t0, t1):
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.int16) / 32768
    return float(np.sqrt((a[int(t0 * 8000):int(t1 * 8000)] ** 2).mean()))

def main():
    planner_tests()
    engine_tests()
    tmp = tempfile.mkdtemp(prefix="tm_smoke_"); video = os.path.join(tmp, "sample.mkv"); srt = os.path.join(HERE, "sample.srt")
    make(video)
    env = dict(os.environ, PYTHONPATH=ROOT)
    # 1) CLI: só os planos (revisão)
    out = os.path.join(tmp, "out")
    subprocess.run([sys.executable, "-m", "trailer_maker", "run", video, "-o", out, "-d", "30", "-n", "2", "--review", "--srt", srt, "--title", "TESTE"], check=True, env=env, capture_output=True)
    p1, p2 = [json.load(open(os.path.join(out, f"sample_v{i}.plan.json"))) for i in (1, 2)]
    check(len(p1["clips"]) >= 6, f"plano v1 tem {len(p1['clips'])} trechos")
    check(abs(p1["duration"] - 30) <= 4, f"duração planejada {p1['duration']} s para alvo 30 s")
    check(p1["style"] != p2["style"], f"versões diferentes ({p1['style']} / {p2['style']})")
    check({(c["scene"], c["start"]) for c in p1["clips"]} != {(c["scene"], c["start"]) for c in p2["clips"]}, "versão 2 monta um trailer diferente")
    check(all(c["end"] - c["start"] >= .1 for c in p1["clips"]), "nenhum trecho curto demais (o clímax tem cortes de 0,2 s)")
    check(max(c["end"] for c in p1["clips"]) <= 80 * .9, "guarda anti-spoiler respeitada")
    hook = next(c for c in p1["clips"] if c["section"] == "hook")
    check(bool(hook["lines"]), "o trecho-gancho carrega uma fala")
    # 2) revisão: remove um trecho e renderiza o plano editado
    p1["clips"] = p1["clips"][1:]
    pe = os.path.join(tmp, "editado.plan.json"); json.dump(p1, open(pe, "w"))
    mp4 = os.path.join(tmp, "editado.mp4")
    subprocess.run([sys.executable, "-m", "trailer_maker", "render", pe, "-o", mp4, "--res", "720"], check=True, env=env, capture_output=True)
    i = probe(mp4)
    check(i["audio"] and i["width"] == 1280 and i["height"] == 720, f"MP4 720p com áudio ({i['duration']:.1f} s)")
    check(os.path.isfile(mp4[:-4] + ".srt"), "legenda .srt exportada")
    check(abs(i["duration"] - sum(x["dur"] for x in __import__("trailer_maker.render", fromlist=["x"]).effective_schedule(p1)[0])) < .1, "duração do MP4 = soma dos blocos")
    sl = p1["schedule"]["slots"]; sil = next(x for x in sl if x["kind"] == "silence"); ti = next(x for x in sl if x["kind"] == "title")
    # tirou 1 trecho do começo: o silêncio e o título andaram para trás o mesmo tanto
    from trailer_maker.render import effective_schedule
    eff = effective_schedule(p1)[1]
    check(audio_rms(mp4, eff["body"] + .1, eff["body"] + eff["slots"][-4]["dur"] - .1) < .001, f"silêncio total antes do título ({eff['body']:.1f} s)")
    check(audio_rms(mp4, eff["title_t"], eff["title_t"] + .4) > .02, "o boom bate no título")
    # 3) servidor
    env2 = dict(env, TRAILER_WORK=os.path.join(tmp, "work"))
    srv = subprocess.Popen([sys.executable, os.path.join(ROOT, "server.py"), "8791"], env=env2, stdout=subprocess.DEVNULL)
    try:
        time.sleep(1.5); B = "http://127.0.0.1:8791"
        def post(u, b=None, raw=None):
            r = urllib.request.Request(B + u, data=raw if raw is not None else json.dumps(b).encode(), method="POST")
            return json.load(urllib.request.urlopen(r))
        def wait(j):
            for _ in range(240):
                s = json.load(urllib.request.urlopen(B + "/api/jobs/" + j))
                if s["state"] != "running": return s
                time.sleep(1)
            return s
        check(b"Trailer Maker" in urllib.request.urlopen(B + "/").read(), "página inicial abre")
        post("/api/upload?name=sample.mkv", raw=open(video, "rb").read()); post("/api/upload?name=sample.srt", raw=open(srt, "rb").read())
        s = wait(post("/api/analyze", {"file": "sample.mkv", "srt": "sample.srt"})["job"])
        check(s["state"] == "done" and s["result"]["scenes"] >= 6 and s["result"]["falas"] == 4, f"análise: {s.get('result') or s['msg']}")
        plans = post("/api/plans", {"file": "sample.mkv", "target": 30, "versions": 2, "title": "TESTE"})["plans"]
        check(len(plans) == 2, "servidor devolve 2 versões")
        plan = plans[0]; plan["clips"][2]["start"] += .3
        s = wait(post("/api/render", {"plan": plan, "res": "720", "subs": "pt"})["job"])
        check(s["state"] == "done", f"render pelo servidor: {s.get('msg')}")
        data = urllib.request.urlopen(B + s["result"]["video"]).read()
        check(len(data) > 100000, f"download do MP4 ({len(data) // 1024} KB)")
        r = urllib.request.Request(B + s["result"]["video"], headers={"Range": "bytes=0-99"})
        check(len(urllib.request.urlopen(r).read()) == 100, "pré-visualização com Range funciona")
        check(len(urllib.request.urlopen(B + "/thumb?file=sample.mkv&t=5").read()) > 1000, "miniatura gerada")
    finally:
        srv.terminate()
    print("\nTODOS OS TESTES PASSARAM")

if __name__ == "__main__":
    main()
