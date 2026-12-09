"""Pontuação própria das cenas: diálogo, ação, emoção, visual, áudio."""
import numpy as np

KW = {"nunca", "sempre", "morte", "morrer", "amor", "prometo", "destino", "mentira", "verdade", "perdão", "adeus", "jamais",
      "sozinho", "salvar", "matar", "vingança", "futuro", "never", "always", "death", "die", "love", "promise", "destiny",
      "lie", "truth", "sorry", "goodbye", "alone", "save", "kill", "revenge", "future", "死", "愛", "約束", "運命", "嘘",
      "真実", "ごめん", "さようなら", "守", "殺", "復讐", "絶対", "未来"}

def line_score(text):
    """(força da fala, ênfase) entre 0 e 1."""
    t = text.strip()
    if not t:
        return 0.0, 0.0
    w = len(t.split()) if " " in t else max(1, len(t) // 3)
    s = 0.4 if 3 <= w <= 16 else (0.2 if w > 16 else 0.1)
    emph = 0.35 * ("?" in t or "？" in t) + 0.35 * ("!" in t or "！" in t) + 0.2 * ("..." in t or "…" in t)
    kw = any(k in t.lower() for k in KW)
    emph += 0.3 * kw
    return min(1.0, s + emph * 0.8 + 0.15 * kw), min(1.0, emph)

def punch_score(text, dur):
    """Fala curta e marcante para trailer: 0,5 a 3,2 s, poucas palavras, pergunta, grito ou frase de efeito."""
    t = text.strip()
    if not t or dur < 0.5 or dur > 3.2:
        return 0.0
    w = len(t.split()) if " " in t else max(1, len(t) // 3)
    short = 1.0 if w <= 4 else 0.75 if w <= 8 else 0.3 if w <= 12 else 0.0
    _, emph = line_score(t)
    fit = 1.0 if 0.7 <= dur <= 2.6 else 0.6
    return round(fit * (0.45 * short + 0.40 * emph + 0.15) * (1.0 if short else 0.5), 3)

def rank(v):
    v = np.asarray(v, float)
    n = len(v)
    return np.full(n, 0.5) if n < 2 else v.argsort().argsort() / (n - 1)

def attach_dialogue(scenes, segments):
    for s in scenes:
        s["dlg"], s["emph"], s["best_seg"] = 0.0, 0.0, None
        s["punch"], s["best_punch"] = 0.0, None
    for g in segments:
        mid = (g["start"] + g["end"]) / 2
        for s in scenes:
            if s["start"] <= mid < s["end"]:
                sc, em = line_score(g.get("text", ""))
                if sc > s["dlg"]:
                    s["dlg"], s["emph"], s["best_seg"] = sc, em, g
                pu = punch_score(g.get("text", ""), g["end"] - g["start"])
                if pu > s["punch"]:
                    s["punch"], s["best_punch"] = pu, g
                break

def score_scenes(scenes):
    if not scenes:
        return
    g = lambda k, d=0.0: np.array([s.get(k, d) for s in scenes], float)
    has = "flow" in scenes[0]
    expo = 1 - np.minimum(1, np.abs(g("luma") - 0.45) / 0.45)
    dark = np.where(g("luma") < 0.07, 0.0, np.where(g("luma") < 0.15, 0.5, 1.0))
    if has:
        visual = (0.30 * rank(g("sharp")) + 0.25 * rank(g("sat")) + 0.25 * expo + 0.20 * rank(g("contrast"))) * dark
        action = 0.45 * rank(g("flow")) + 0.25 * rank(g("motion")) + 0.15 * rank(g("pace")) + 0.15 * rank(g("burst"))
    else:
        visual = (0.4 * rank(g("sharp")) + 0.3 * rank(g("sat")) + 0.3 * expo) * dark
        action = 0.7 * rank(g("motion")) + 0.3 * rank(g("pace"))
    audio = 0.6 * rank(g("rms_peak")) + 0.4 * rank(g("rise"))
    dialogue = g("dlg")
    emotion = 0.4 * rank(g("rms_dyn")) + 0.35 * g("emph") + 0.25 * (dialogue > 0) * (1 - action)
    closeup = np.minimum(1.0, g("face") / 0.12)          # rosto grande no quadro
    impact = 0.35 * rank(g("flow_peak")) + 0.20 * rank(g("contrast")) + 0.20 * rank(g("burst")) + 0.25 * rank(g("rms_peak"))
    for i, s in enumerate(scenes):
        s["scores"] = {k: round(float(v[i]), 3) for k, v in
                       dict(visual=visual, action=action, audio=audio, dialogue=dialogue, emotion=emotion,
                            closeup=closeup, impact=impact).items()}
