import argparse, json, os, sys
from .pipeline import make_all, analyze_file
from .render import render

def main(argv=None):
    ap = argparse.ArgumentParser(prog="trailer_maker", description="UP DUB+ Trailer Maker")
    sp = ap.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("run", help="analisa, planeja e renderiza")
    r.add_argument("video"); r.add_argument("-o", "--out", default="trailers")
    r.add_argument("-d", "--duration", type=int, default=60, help="30, 60, 90 ou 120 segundos")
    r.add_argument("-n", "--versions", type=int, default=1); r.add_argument("--style", default="auto", choices=["auto", "shonen", "suspense", "epic", "balanced", "action", "drama", "mystery"],
              help="shonen/suspense/epic = cinematográfico (3 atos); balanced/action/drama/mystery = clássico")
    r.add_argument("--title", default=""); r.add_argument("--res", default="1080", choices=["720", "1080", "4k"])
    r.add_argument("--subs", default="pt", choices=["pt", "orig", "both", "none"]); r.add_argument("--no-burn", action="store_true", help="não gravar legenda no vídeo (só o .srt)")
    r.add_argument("--srt", help="legenda pronta do vídeo"); r.add_argument("--lang", help="idioma falado (ja, en, pt...)")
    r.add_argument("--model", default="small"); r.add_argument("--translate", action="store_true", help="traduzir as falas para português")
    r.add_argument("--music"); r.add_argument("--music-vol", type=float, default=.5); r.add_argument("--spoiler", type=float, default=.12)
    r.add_argument("--review", action="store_true", help="só gera os planos (.plan.json) para você revisar")
    r.add_argument("--cards", nargs="*", metavar="TEXTO", help="até 3 frases das cartelas (padrão: frases prontas; --cards sem nada = sem cartelas)")
    r.add_argument("--no-stinger", action="store_true", help="sem a cena final depois do título")
    r.add_argument("--letterbox", action="store_true", help="barras pretas 2.39:1")
    r.add_argument("--sfx", type=float, default=1.0, help="intensidade dos efeitos sonoros: 0 desliga, 1 normal, 1.5 forte")
    p = sp.add_parser("render", help="renderiza um plano revisado"); p.add_argument("plan"); p.add_argument("-o", "--out", required=True)
    p.add_argument("--res", default="1080", choices=["720", "1080", "4k"]); p.add_argument("--subs", default="pt", choices=["pt", "orig", "both", "none"])
    p.add_argument("--music"); p.add_argument("--music-vol", type=float, default=.5)
    p.add_argument("--letterbox", action="store_true"); p.add_argument("--sfx", type=float, default=1.0)
    e = sp.add_parser("engine", help="mostra qual motor está em uso (Rust ou Python)")
    a = ap.parse_args(argv)
    if a.cmd == "engine":
        from . import engine
        print(json.dumps({"backend": engine.backend(), "binary": engine.binary()}, ensure_ascii=False)); return
    last = [""]
    def prog(v, m):
        if m != last[0]:
            print(f"[{int(v * 100):3d}%] {m}", flush=True); last[0] = m
    if a.cmd == "run":
        os.makedirs(a.out, exist_ok=True)
        res = make_all(a.video, a.out, a.duration, a.versions, a.style, a.title, a.res, a.subs, a.music, a.music_vol, a.lang, a.model,
                       a.srt, a.translate, a.spoiler, not a.no_burn, a.review, prog,
                       a.cards, not a.no_stinger, a.letterbox, a.sfx)
    else:
        plan = json.load(open(a.plan, encoding="utf-8"))
        res = [render(plan, a.out, a.res, a.subs, a.music, a.music_vol, True, True, prog, a.letterbox, a.sfx)]
    print(json.dumps(res, ensure_ascii=False, indent=1))

if __name__ == "__main__":
    main()
