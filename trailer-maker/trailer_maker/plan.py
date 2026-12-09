"""Motor 4 e 5: seleção dos melhores momentos e arco do trailer (algoritmo próprio).

Estrutura: mistério -> fala-gancho -> construção -> montagem de ação (cortes cada vez mais curtos)
-> momento dramático -> cartão de título. Evita o final do vídeo (spoiler) e cenas parecidas.
"""
import random
import numpy as np
from . import engine

SEC_ORDER = ["mystery", "hook", "build", "action", "drama"]
STYLES = {
    "balanced": dict(mystery=.14, hook=.16, build=.30, action=.28, drama=.12),
    "action":   dict(mystery=.10, hook=.12, build=.24, action=.46, drama=.08),
    "drama":    dict(mystery=.16, hook=.22, build=.30, action=.12, drama=.20),
    "mystery":  dict(mystery=.30, hook=.20, build=.28, action=.14, drama=.08),
}
WINDOWS = dict(mystery=(0, .40), hook=(0, .75), build=(.08, .80), action=(.15, .88), drama=(.25, .88))
CLIPLEN = dict(mystery=(3.0, 4.5), hook=(2.5, 6.0), build=(2.0, 3.5), drama=(3.0, 6.0))
AVG = dict(mystery=3.7, hook=4.0, build=2.7, action=1.35, drama=4.5)
TRANS = dict(hook=("fade", .5), build=("cut", 0), action=("cut", 0), drama=("fadeblack", .5))
TITLE_TRANS = ("fadeblack", .7)

def sec_score(sec, s):
    c = s["scores"]
    return dict(mystery=.45 * c["visual"] + .30 * (1 - c["action"]) + .25 * (1 - c["audio"]),
                hook=.65 * c["dialogue"] + .20 * c["emotion"] + .15 * c["visual"],
                build=.30 * c["visual"] + .30 * c["action"] + .20 * c["audio"] + .20 * c["emotion"],
                action=.60 * c["action"] + .25 * c["audio"] + .15 * c["visual"],
                drama=.50 * c["emotion"] + .30 * c["dialogue"] + .20 * c["audio"])[sec]

def sim(a, b):
    x, y = np.array(a["sig"]), np.array(b["sig"])
    return float(x @ y / (np.linalg.norm(x) * np.linalg.norm(y) + 1e-9))

def best_window(an, a, b, L):
    fps, d = an["fps"], an["diff"]
    i0, i1, n = int(a * fps), int(b * fps), max(1, int(round(L * fps)))
    if i1 - i0 <= n:
        return a, b
    cs = np.concatenate([[0], np.cumsum(d[i0:i1])])
    k = int((cs[n:] - cs[:-n]).argmax())
    return a + k / fps, a + k / fps + L

def dlg_window(s, lo, hi):
    g = s["best_seg"]
    a, b = max(s["start"] + .15, g["start"] - .4), min(s["end"] - .1, g["end"] + .5)
    if b - a > hi:
        b = a + hi
    if b - a < lo:
        b = min(s["end"] - .1, a + lo); a = max(s["start"] + .15, b - lo)
    return a, b

def free_window(s, clips, L):
    occ = [(c["start"], c["end"]) for c in clips if c["scene"] == s["id"]]
    x, b = s["start"] + .2, s["end"] - .15
    while x + L <= b + 1e-6:
        if all(x + L <= o0 - .3 or x >= o1 + .3 for o0, o1 in occ):
            return x, x + L
        x += .5
    return None

def clip_lines(an, a, b):
    out = []
    for g in an.get("segments", []):
        s, e = max(g["start"], a), min(g["end"], b)
        if e - s >= .3:
            out.append({"start": round(s - a, 2), "end": round(e - a, 2), "text": g["text"], "text_pt": g.get("text_pt")})
    return out

def _mk(an, sec, s, a, b):
    top = sorted(s["scores"].items(), key=lambda kv: -kv[1])[:2]
    return {"section": sec, "scene": s["id"], "start": round(a, 2), "end": round(b, 2), "scores": s["scores"],
            "reason": f"{sec}: " + ", ".join(f"{k} {v:.2f}" for k, v in top), "lines": clip_lines(an, a, b)}

def overlap_total(secs):
    first, tot = True, 0.0
    for sec in secs:
        if not first:
            tot += TRANS.get(sec, ("cut", 0))[1]
        first = False
    return tot + TITLE_TRANS[1]

def build_plan(an, target=60, style="balanced", version=0, title="", tagline="EM BREVE", spoiler=.12, used=None, seed=1234):
    rng = random.Random(seed + version * 977)
    D = an["duration"]
    scenes = [s for s in an["scenes"] if s["dur"] >= 1.2 and s["luma"] >= .07]
    title_len = 3.5 if target >= 45 else 3.0
    body = max(5.0, target - title_len + 1.5)
    fr, used, picked, taken = STYLES[style], used or set(), {}, []
    for sec in SEC_ORDER:
        budget = body * fr[sec]
        lo, hi = WINDOWS[sec][0], min(WINDOWS[sec][1], 1 - spoiler)
        ids = {c["scene"] for v in picked.values() for c in v}
        cand = [s for s in scenes if lo * D <= s["start"] and s["end"] <= hi * D + .01 and s["id"] not in ids]
        key = {s["id"]: sec_score(sec, s) * (1 + .12 * rng.random()) * (.4 if s["id"] in used else 1) for s in cand}
        cand.sort(key=lambda s: -key[s["id"]])
        if sec == "hook":
            cand = [s for s in cand if s["best_seg"]] or cand
        n_t, chosen = max(1, round(budget / AVG[sec])), []
        for s in cand:
            if len(chosen) >= n_t:
                break
            if any(abs(s["start"] - t["start"]) < max(6, D / 80) or sim(s, t) > .97 for t in taken):
                continue
            chosen.append(s); taken.append(s)
        if sec in ("mystery", "hook", "build"):
            chosen.sort(key=lambda s: s["start"])
        elif sec == "action":
            chosen.sort(key=lambda s: s["scores"]["action"] + .3 * s["scores"]["audio"])
        clips = []
        for k, s in enumerate(chosen):
            a0, b0 = s["start"] + .2, s["end"] - .15
            if sec == "action":
                L = 1.9 - 1.1 * (k / max(1, len(chosen) - 1))
            else:
                lo_l, hi_l = CLIPLEN[sec]; L = min(hi_l, max(lo_l, budget / len(chosen)))
            if sec in ("hook", "drama") and s["best_seg"]:
                a, b = dlg_window(s, *CLIPLEN[sec])
            elif sec == "mystery":
                a, b = a0, min(b0, a0 + L)
            elif b0 - a0 <= L:
                a, b = a0, b0
            elif sec in ("build", "action"):
                a, b = best_window(an, a0, b0, L)
            else:
                m = (a0 + b0) / 2; a, b = m - L / 2, m + L / 2
            clips.append(_mk(an, sec, s, a, b))
        if clips:
            picked[sec] = clips
    flat = lambda: [c for sec in SEC_ORDER for c in picked.get(sec, [])]
    ov = lambda: overlap_total([s for s in SEC_ORDER if s in picked])
    total = lambda: sum(c["end"] - c["start"] for c in flat()) + title_len - ov()
    for _ in range(60):  # ajusta para a duração pedida
        t = total()
        if t > target + 1:
            pool = [c for sec in ("build", "action") for c in picked.get(sec, [])]
            if not pool:
                break
            w = min(pool, key=lambda c: sec_score(c["section"], {"scores": c["scores"]}))
            picked[w["section"]].remove(w)
            if not picked[w["section"]]:
                del picked[w["section"]]
        elif t < target - 2:  # faltou tempo: reaproveita outro trecho livre de cenas boas
            deficit, done = target - t, False
            sec, L = ("build", 2.4) if deficit > 4 else ("action", 1.4)
            for s in sorted(scenes, key=lambda s: -sec_score(sec, s)):
                if s["end"] > (1 - spoiler) * D + .01:
                    continue
                w = free_window(s, flat(), L)
                if w:
                    c = _mk(an, sec, s, *w)
                    picked.setdefault(sec, []).append(c)
                    picked[sec].sort(key=lambda c: (c["start"] if sec == "build" else 0))
                    done = True; break
            if not done:
                break
        else:
            break
    clips = flat()
    for i, c in enumerate(clips):
        c["id"] = i
    secs = [s for s in SEC_ORDER if s in picked]
    return {"source": an["source"], "duration": round(total(), 2), "target": target, "style": style, "version": version + 1,
            "title": {"text": title, "tagline": tagline, "duration": title_len}, "clips": clips,
            "transitions": {s: TRANS.get(s, ("cut", 0)) for s in secs}, "title_transition": TITLE_TRANS,
            "used_scenes": sorted({c["scene"] for c in clips})}

# ------------------------------------------------------------------ modo cinematográfico (3 atos)
# O roteiro (blocos de tempo alinhados às batidas) vem do motor Rust (engine.schedule); aqui cada bloco de clipe
# recebe a melhor cena para o seu papel: atmosfera, fala-gancho, ação, reação (close), clímax ou stinger.
CINE = ("shonen", "suspense", "epic")
CINE_NAMES = {"shonen": "ação frenética", "suspense": "suspense", "epic": "épico"}
STYLE_BPM = {"shonen": 140.0, "suspense": 96.0, "epic": 120.0}
ROLE_LABEL = {"atmos": "atmosfera", "hook": "fala-gancho", "action": "ação", "reaction": "reação", "climax": "clímax", "stinger": "stinger"}
ROLE_WIN = dict(atmos=(0, .45), hook=(0, .65), action=(.10, 1), reaction=(.10, 1), climax=(.30, 1), stinger=(.10, 1))
DEFAULT_CARDS = ["EM UM MUNDO...", "ONDE NADA É O QUE PARECE", "UMA ESCOLHA MUDARÁ TUDO"]

def role_score(role, s, faces=True):
    c = s["scores"]
    action, visual = c["action"], c["visual"]
    impact, closeup = c.get("impact", action), c.get("closeup", 0.0)
    punch = s.get("punch", c["dialogue"])
    if role == "atmos":
        return .45 * visual + .25 * (1 - action) + .20 * (1 - closeup) + .10 * (1 - c["audio"])
    if role == "hook":
        return .60 * punch + .20 * c["emotion"] + .20 * visual
    if role == "action":
        return .50 * action + .20 * impact + .15 * visual + .15 * c["audio"]
    if role == "reaction":
        return (.50 * closeup + .25 * c["emotion"] + .15 * visual + .10 * (1 - action)) if faces \
            else (.45 * c["emotion"] + .30 * visual + .25 * (1 - action))
    if role == "climax":
        return .45 * impact + .30 * action + .15 * c["audio"] + .10 * visual
    return .45 * punch + .25 * c["emotion"] + .30 * visual           # stinger

def pick_window(an, s, L, occ, prefer="motion"):
    """Janela de L segundos dentro da cena, sem encostar nas já usadas: onde há mais movimento, ou no meio."""
    a0, b1 = s["start"] + .2, s["end"] - .15
    fps, d = an["fps"], an["diff"]
    best, x = None, a0
    while x + L <= b1 + 1e-6:
        if all(x + L <= o0 - .3 or x >= o1 + .3 for o0, o1 in occ):
            if prefer == "motion":
                seg = d[int(max(0, x - .25) * fps): int((x + L + .25) * fps) + 1]
                sc = float(np.mean(seg)) * 10 if len(seg) else 0.0
            else:
                sc = 1 - abs(x + L / 2 - (s["start"] + s["end"]) / 2) / max(.5, (s["end"] - s["start"]) / 2)
            if best is None or sc > best[0]:
                best = (sc, x)
        x += .25
    return None if best is None else (best[1], best[1] + L)

def hook_window(s, L):
    """Janela de L segundos que contém a fala marcante inteira."""
    g = s.get("best_punch") or s.get("best_seg")
    if not g or g["end"] - g["start"] > L - .15:
        return None
    a = max(s["start"] + .15, g["start"] - .25)
    b = a + L
    if b > s["end"] - .1:
        b = s["end"] - .1; a = b - L
    if a < s["start"] + .1 or g["start"] < a - .02 or g["end"] > b + .02:
        return None
    return a, b

def _mk_cine(an, role, s, a, b, slot):
    top = sorted(s["scores"].items(), key=lambda kv: -kv[1])[:2]
    return {"section": role, "role": role, "slot": slot["i"], "scene": s["id"], "start": round(a, 3), "end": round(a + slot["dur"], 3),
            "scores": s["scores"], "act": slot["act"], "flash": slot["flash"],
            "reason": f"{ROLE_LABEL[role]}: " + ", ".join(f"{k} {v:.2f}" for k, v in top), "lines": clip_lines(an, a, b)}

def build_cinematic_plan(an, target=60, style="epic", version=0, title="", tagline="EM BREVE", spoiler=.12, used=None, seed=1234,
                         cards=None, stinger=True, beat_map=None):
    rng = random.Random(seed + version * 977)
    D, used = an["duration"], used or set()
    texts = [t.strip() for t in (DEFAULT_CARDS if cards is None else cards) if t and t.strip()][:3]
    bm = beat_map or engine.grid(STYLE_BPM[style], target + 5)
    sched = engine.schedule(target, style, len(texts), stinger, bm, STYLE_BPM[style])
    faces = an.get("faces", True)
    scenes = [s for s in an["scenes"] if s["dur"] >= .9 and s["luma"] >= .07]
    occ, count, clips, prev = {}, {}, [], None
    n_slots = max(1, sum(1 for x in sched["slots"] if x["kind"] in ("clip", "stinger")))
    done = 0
    for slot in sched["slots"]:
        if slot["kind"] not in ("clip", "stinger"):
            continue
        role, L = slot["role"], slot["dur"]
        found = None
        for lo, hi in (ROLE_WIN[role], (0, 1)):
            hi = min(hi, 1 - spoiler)
            pool = [s for s in scenes if lo * D <= s["start"] and s["end"] <= hi * D + .01 and s["dur"] >= L + .3]
            rank_ = []
            for s in pool:
                v = role_score(role, s, faces) * (1 + .12 * rng.random()) * (.3 if s["id"] in used else 1) * (.55 ** count.get(s["id"], 0))
                if prev is not None and sim(s, prev) > .97:
                    v *= .5
                rank_.append((v, s))
            rank_.sort(key=lambda x: -x[0])
            for v, s in rank_[:60]:
                w = hook_window(s, L) if role == "hook" else pick_window(an, s, L, occ.get(s["id"], []), "motion" if role in ("action", "climax") else "mid")
                if w:
                    found = (s, w); break
            if found or role != "hook":
                if found:
                    break
            if found:
                break
        if not found and role == "hook":      # sem fala marcante: usa uma cena de clima no lugar
            slot = dict(slot, role="atmos"); role = "atmos"
            for v, s in sorted(((role_score("atmos", s, faces), s) for s in scenes if s["end"] <= (1 - spoiler) * D + .01 and s["dur"] >= L + .3), key=lambda x: -x[0])[:60]:
                w = pick_window(an, s, L, occ.get(s["id"], []), "mid")
                if w:
                    found = (s, w); break
        if not found:
            continue
        s, (a, b) = found
        occ.setdefault(s["id"], []).append((a, b)); count[s["id"]] = count.get(s["id"], 0) + 1; prev = s
        clips.append(_mk_cine(an, role, s, a, b, slot))
        done += 1
    for i, c in enumerate(clips):
        c["id"] = i
    # blocos sem cena (vídeo curto demais) saem do roteiro
    have = {c["slot"] for c in clips}
    sched["slots"] = [x for x in sched["slots"] if x["kind"] not in ("clip", "stinger") or x["i"] in have]
    t = 0.0
    for x in sched["slots"]:
        x["t"] = t; t += x["dur"]
    sched["total"] = t
    return {"mode": "cinematic", "source": an["source"], "duration": round(t, 2), "target": target, "style": style, "version": version + 1,
            "title": {"text": title, "tagline": tagline, "duration": sched["title_dur"]}, "cards": texts, "stinger": bool(stinger),
            "schedule": sched, "bpm": round(sched["bpm"], 1), "clips": clips, "used_scenes": sorted({c["scene"] for c in clips})}

def make_plans(an, target=60, versions=1, style="auto", title="", tagline="EM BREVE", spoiler=.12, cards=None, stinger=True, beat_map=None):
    """style: shonen / suspense / epic (cinematográfico, o padrão), auto (varia por versão) ou os estilos clássicos."""
    cine = ["epic", "shonen", "suspense"]
    classic = ["balanced", "action", "drama", "mystery"]
    plans, used = [], set()
    for v in range(versions):
        st = cine[v % 3] if style == "auto" else style
        if st in CINE:
            p = build_cinematic_plan(an, target, st, v, title, tagline, spoiler, used, cards=cards, stinger=stinger, beat_map=beat_map)
        else:
            p = build_plan(an, target, st if st in STYLES else classic[v % 4], v, title, tagline, spoiler, used)
        used |= set(p["used_scenes"]); plans.append(p)
    return plans
