"""Motor em Python puro (numpy) com a mesma interface do motor Rust (`trailer-engine`).

Só é usado quando o binário Rust não foi compilado. Os números batem com os do Rust: o teste de paridade confere o
roteiro (igual) e as batidas (mesmo andamento). Fica mais lento, principalmente em músicas longas.
"""
import math
import wave
import numpy as np

RATE = 48000
ENERGY_STEP = 0.25

# ---------------------------------------------------------------- batidas

def _fft_size(rate):
    return 1 << int(min(13, max(8, round(math.log2(rate * 0.0464)))))

def _flux(x, n, hop):
    win = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(n) / n)).astype(np.float32)
    frames = (len(x) - n) // hop + 1
    scale = 4.0 / n
    out = np.zeros(frames, np.float32)
    prev = None
    step = 512
    for a in range(0, frames, step):
        b = min(frames, a + step)
        idx = (np.arange(a, b)[:, None] * hop) + np.arange(n)[None, :]
        mag = np.abs(np.fft.rfft(x[idx] * win, axis=1))[:, 1:n // 2] * scale
        lvl = np.log1p(1000.0 * mag).astype(np.float32)
        full = lvl if prev is None else np.vstack([prev, lvl])
        d = np.maximum(full[1:] - full[:-1], 0).sum(1)
        out[a + (0 if prev is not None else 1):b] = d if prev is not None else d
        prev = lvl[-1:]
    out[0] = 0
    return out

def _normalise(env, frame_s):
    w = max(2, int(round(0.5 / frame_s)))
    pre = np.concatenate([[0], np.cumsum(env.astype(np.float64))])
    i = np.arange(len(env))
    a, b = np.maximum(i - w, 0), np.minimum(i + w + 1, len(env))
    avg = (pre[b] - pre[a]) / (b - a)
    out = np.maximum(env - avg, 0).astype(np.float32)
    top = np.sort(out)[len(out) * 995 // 1000] if len(out) else 0
    if top > 1e-6:
        out = np.minimum(out / top, 1.0)
    return out

def _pick_peaks(env, frame_s):
    r = max(2, int(round(0.045 / frame_s)))
    thr = max(0.08, float(env.mean() + env.std()))
    at, st = [], []
    for i in np.nonzero(env >= thr)[0]:
        a, b = max(0, i - r), min(len(env), i + r + 1)
        if (env[a:i] < env[i]).all() and (env[i + 1:b] <= env[i]).all():
            at.append(int(i)); st.append(float(env[i]))
    return at, st

def _fit_grid(env, frame_s):
    min_lag, max_lag = int(60 / 190 / frame_s), int(60 / 65 / frame_s)
    n = len(env)
    if n < max_lag * 6:
        return None
    c = env - env.mean()
    best_lag, best = 0, -1e18
    for lag in range(min_lag, max_lag + 1):
        ac = float((c[:n - lag] * c[lag:]).sum()) / (n - lag)
        bpm = 60 / (lag * frame_s)
        prior = math.exp(-0.5 * (math.log2(bpm / 120) / 0.9) ** 2)
        if ac * prior > best:
            best_lag, best = lag, ac * prior
    if best <= 0:
        return None
    grid = np.arange(n, dtype=np.float64)
    at = lambda t: np.interp(t, grid, env, left=0, right=0)
    p0, top, found = float(best_lag), -1e18, (float(best_lag), 0.0)
    period = p0 * 0.97
    while period <= p0 * 1.03:
        phases = np.arange(0, period, 0.5)
        ks = np.arange(0, int(n / period) + 2)
        t = phases[:, None] + ks[None, :] * period
        valid = t < n - 1
        v = at(t) + 0.5 * (at(t - 1) + at(t + 1))
        score = (v * valid).sum(1) / np.maximum(valid.sum(1), 1)
        k = int(score.argmax())
        if score[k] > top:
            top, found = float(score[k]), (period, float(phases[k]))
        period += p0 * 0.0005
    overall = float(env.sum()) / n * 2
    return found[0], found[1], top / max(overall, 1e-9)

def _energy(x, rate):
    step = int(rate * ENERGY_STEP)
    out = []
    for a in range(0, len(x), step):
        c = x[a:a + step]
        rms = math.sqrt(float((c.astype(np.float64) ** 2).mean()))
        out.append(min(1, max(0, (20 * math.log10(rms + 1e-5) + 60) / 60)))
    return out

def _drop(energy, duration):
    w = int(2.0 / ENERGY_STEP)
    if len(energy) < w * 3:
        return None
    e = np.array(energy)
    best, at = 0.0, None
    for i in range(w, len(e) - w):
        t = i * ENERGY_STEP
        if t < duration * 0.2 or t > duration * 0.97:
            continue
        rise = e[i:i + w].mean() - e[i - w:i].mean()
        if rise > best:
            best, at = rise, t
    return at if best >= 0.10 else None

def analyze_beats(mono, rate):
    mono = np.asarray(mono, np.float32)
    duration = len(mono) / rate
    m = {"duration": duration, "tempo": 0.0, "offset": 0.0, "beats": [], "onsets": [], "strength": [],
         "energy": _energy(mono, rate), "energy_step": ENERGY_STEP, "drop": None}
    m["drop"] = _drop(m["energy"], duration)
    n, hop = _fft_size(rate), max(64, int(round(rate * 0.0116)))
    if len(mono) < n * 4:
        return m
    frame_s, lag = hop / rate, (n // 4) / rate
    env = _normalise(_flux(mono, n, hop), frame_s)
    at, st = _pick_peaks(env, frame_s)
    m["onsets"], m["strength"] = [i * frame_s + lag for i in at], st
    g = _fit_grid(env, frame_s)
    if g and g[2] >= 1.6:
        ps = g[0] * frame_s
        m["tempo"], m["offset"] = 60 / ps, g[1] * frame_s + lag
        t = m["offset"]
        while t < duration:
            m["beats"].append(t); t += ps
    return m

def read_wav(path):
    with wave.open(path, "rb") as w:
        ch, sw, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if sw == 2:
        a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    elif sw == 4:
        a = np.frombuffer(raw, np.int32).astype(np.float32) / 2147483648
    else:
        raise RuntimeError(f"WAV de {sw * 8} bits não suportado no motor em Python")
    return a.reshape(-1, ch), sr

def write_wav(path, stereo, rate=RATE):
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes((np.clip(stereo, -1, 1) * 32767).round().astype("<i2").tobytes())

def synthetic(bpm, duration, offset=0.0):
    period = 60 / min(240, max(40, bpm))
    beats, t = [], max(0.0, offset)
    while t < duration:
        beats.append(t); t += period
    steps = math.ceil(duration / ENERGY_STEP)
    return {"duration": duration, "tempo": 60 / period, "offset": offset, "beats": beats, "onsets": list(beats),
            "strength": [1.0 if i % 4 == 0 else 0.7 for i in range(len(beats))],
            "energy": [0.3 + 0.7 * i / max(1, steps) for i in range(steps)], "energy_step": ENERGY_STEP, "drop": None}

def cuts(bm, sub=1, min_strength=0.5):
    sub = max(1, sub)
    allc, beats = [], bm.get("beats", [])
    for a, b in zip(beats, beats[1:]):
        allc += [a + (b - a) * k / sub for k in range(sub)]
    if beats:
        allc.append(beats[-1])
    allc += [t for t, s in zip(bm.get("onsets", []), bm.get("strength", [])) if s >= min_strength]
    allc.sort()
    out = []
    for t in allc:
        if not out or t - out[-1] > 0.03:
            out.append(t)
    return out

# ---------------------------------------------------------------- roteiro

SHAPES = {"shonen": ((.22, .46, .32), (.8, .9, .9)), "suspense": ((.40, .42, .18), (1.25, 1.15, 1.0)),
          "epic": ((.30, .45, .25), (1.0, 1.0, 1.0))}
ALIASES = {"shonen": "shonen", "acao": "shonen", "ação": "shonen", "action": "shonen", "suspense": "suspense",
           "misterio": "suspense", "mistério": "suspense", "mystery": "suspense", "epic": "epic", "epico": "epic",
           "épico": "epic", "drama": "epic"}

def parse_style(name):
    k = ALIASES.get(str(name).strip().lower())
    if not k:
        raise ValueError(f"estilo desconhecido: {name}")
    return k

def _nearest_in(cs, target, lo, hi):
    import bisect
    i = bisect.bisect_left(cs, lo)
    best = None
    while i < len(cs) and cs[i] <= hi:
        if best is None or abs(cs[i] - target) < abs(best - target):
            best = cs[i]
        i += 1
    return best

def _nearest(cs, target, within):
    return _nearest_in(cs, target, target - within, target + within)

def _role(act, k):
    if act == 1:
        return "atmos" if k == 0 else "hook" if k == 1 else "reaction" if k % 3 == 0 else "atmos"
    if act == 2:
        return "reaction" if k % 3 == 2 else "action"
    return "climax"

def _fill(slots, act, a0, a1, frm, to, mn, cs):
    ln = a1 - a0
    if ln < 0.1:
        return
    t, k = a0, 0
    while a1 - t > 1e-6:
        p = min(1, max(0, (t - a0) / ln))
        role = _role(act, k)
        d = frm + (to - frm) * p
        if role == "hook":
            d = max(d, 2.4)
        d = max(d, mn)
        if a1 - t <= d * 1.4:
            end = a1
        else:
            c = _nearest_in(cs, t + d, max(t + 0.6 * d, t + mn), t + 1.45 * d)
            end = c if c is not None else t + d
        if a1 - end < mn * 0.8:
            end = a1
        slots.append({"i": 0, "act": act, "kind": "clip", "role": role, "t": t, "dur": end - t, "flash": act == 3,
                      "whoosh": act == 2 and end - t < 1.4, "hit": act == 3, "card": None})
        t, k = end, k + 1

def _plain(act, kind, t, dur):
    return {"i": 0, "act": act, "kind": kind, "role": "stinger" if kind == "stinger" else "none", "t": t, "dur": dur,
            "flash": False, "whoosh": False, "hit": False, "card": None}

def build_schedule(target, style, cards, stinger, bm):
    style = parse_style(style)
    target = max(15.0, target)
    long = target >= 45
    title_dur = 3.0 if long else 2.5
    stinger = stinger and target >= 25
    stinger_len, gap = (1.5, 2.0 if long else 1.0) if stinger else (0.0, 0.0)
    silence = 0.8 if long else 0.6
    body = max(6.0, target - title_dur - gap - stinger_len - silence)
    card_len = 1.9 if long else 1.5
    cards = min(3, cards)
    share, stretch = SHAPES[style]
    beat_cuts = cuts(bm, 1, 0.6)
    n1 = _nearest(beat_cuts, body * share[0], 0.6)
    b1 = max(3.0, n1 if n1 is not None else body * share[0])
    by_share = body * (share[0] + share[1])
    d = bm.get("drop")
    if d is not None and abs(d - by_share) <= body * 0.15:
        b2 = d
    else:
        n2 = _nearest(beat_cuts, by_share, 0.6)
        b2 = n2 if n2 is not None else by_share
    b2 = max(min(b2, body - 1.5), b1 + 3.0)
    b1 = max(min(b1, b2 - 3.0), 1.0)
    snap_end = lambda frm, want: (lambda c: c if c is not None else frm + want)(_nearest(beat_cuts, frm + want, 0.45))
    cards_at = []
    a1_from, a2_from, a2_to = 0.0, b1, b2
    if cards >= 1:
        end = min(snap_end(0.0, card_len), b1 - 1.0)
        cards_at.append((0, 0.0, end)); a1_from = end
    if cards >= 3:
        end = min(snap_end(b1, card_len), b2 - 2.0)
        cards_at.append((1, b1, end - b1)); a2_from = end
    if cards >= 2:
        n = _nearest(beat_cuts, b2 - card_len, 0.45)
        start = max(n if n is not None else b2 - card_len, a2_from + 1.0)
        cards_at.append((2, start, b2 - start)); a2_to = start
    slots = []
    c1, c2 = cuts(bm, 1, 0.6), cuts(bm, 2, 0.5)
    period = 60 / bm["tempo"] if bm.get("tempo", 0) > 0 else 0.5
    c3 = cuts(bm, 4 if period > 0.5 else 2, 0.35)
    _fill(slots, 1, a1_from, b1, 4.0 * stretch[0], 2.5 * stretch[0], 1.8, c1)
    _fill(slots, 2, a2_from, a2_to, 2.0 * stretch[1], 0.8 * stretch[1], 0.6, c2)
    _fill(slots, 3, b2, body, 0.5 * stretch[2], 0.2 * stretch[2], 0.16, c3)
    for card, t, dur in cards_at:
        s = _plain(1 if t < b1 else 2 if t < b2 else 3, "card", t, dur); s["card"] = card; slots.append(s)
    slots.sort(key=lambda s: s["t"])
    t = body
    for kind, dur in (("silence", silence), ("title", title_dur), ("black", gap), ("stinger", stinger_len)):
        if dur > 0:
            slots.append(_plain(0, kind, t, dur)); t += dur
    for i, s in enumerate(slots):
        s["i"] = i
    return {"target": target, "total": t, "style": style, "bpm": bm.get("tempo", 0.0), "beat_offset": bm.get("offset", 0.0),
            "act_starts": [0.0, b1, b2], "body": body, "title_t": body + silence, "title_dur": title_dur,
            "drop": bm.get("drop"), "slots": slots}

# ---------------------------------------------------------------- sons e mixagem

def _onepole(x, a):
    y = np.empty_like(x); s = 0.0
    a = np.broadcast_to(np.asarray(a, np.float32), x.shape)
    for i in range(len(x)):
        s += a[i] * (x[i] - s); y[i] = s
    return y

def _noise(n, seed):
    return np.random.default_rng(seed).uniform(-1, 1, n).astype(np.float32)

def _widen(m):
    r = np.concatenate([np.zeros(24, np.float32), m[:-24]])
    return np.stack([m, r], 1).astype(np.float32)

def _peak(x, p):
    m = float(np.abs(x).max())
    return x * (p / m) if m > 1e-9 else x

def _t(sec):
    n = int(sec * RATE); return n, np.arange(n) / RATE

def sfx_boom():
    n, t = _t(2.4)
    ph = 2 * np.pi * np.cumsum(38 + 72 * np.exp(-t * 7)) / RATE
    x = np.sin(ph) * np.exp(-t * 1.9) + 0.5 * _onepole(_noise(n, 1), 0.06) * 3 * np.exp(-t * 13)
    return _widen(_peak(x.astype(np.float32), 0.95))

def sfx_riser():
    n, t = _t(3.0); u = t / 3.0
    ph = 2 * np.pi * np.cumsum(150 + 1900 * u * u) / RATE
    x = (0.7 * _onepole(_noise(n, 2), 0.02 + 0.5 * u * u) + 0.22 * np.sin(ph)) * u ** 2.2
    k = int(0.02 * RATE); x[-k:] *= np.linspace(1, 0, k)
    return _widen(_peak(x.astype(np.float32), 0.9))

def sfx_whoosh():
    n, t = _t(0.7); u = t / 0.7
    nz = _noise(n, 3)
    x = (_onepole(nz, 0.04 + 0.45 * u) - _onepole(nz, 0.015)) * np.sin(np.pi * u) ** 2
    return _widen(_peak(x.astype(np.float32), 0.8))

def sfx_hit():
    n, t = _t(0.4)
    ph = 2 * np.pi * np.cumsum(60 + 120 * np.exp(-t * 30)) / RATE
    nz = _noise(n, 4)
    x = 0.8 * np.sin(ph) * np.exp(-t * 18) + 0.5 * (nz - _onepole(nz, 0.3)) * np.exp(-t * 28) + 0.15 * np.sin(2 * np.pi * 2300 * t) * np.exp(-t * 40)
    return _widen(_peak(x.astype(np.float32), 0.9))

SFX = {"boom": sfx_boom, "riser": sfx_riser, "whoosh": sfx_whoosh, "hit": sfx_hit}

def _resample_stereo(a, sr):
    a = a if a.shape[1] == 2 else np.repeat(a[:, :1], 2, 1)
    n = int(round(len(a) * RATE / sr))
    pos = np.arange(n) * sr / RATE
    return np.stack([np.interp(pos, np.arange(len(a)), a[:, c]) for c in (0, 1)], 1).astype(np.float32)

def load_bank(directory=None):
    import os
    bank = {k: f() for k, f in SFX.items()}
    for k in SFX:
        p = os.path.join(directory or "", f"{k}.wav")
        if directory and os.path.isfile(p):
            try:
                a, sr = read_wav(p); bank[k] = _resample_stereo(a, sr)
            except Exception:
                pass
    return bank

def write_bank(directory):
    import os
    os.makedirs(directory, exist_ok=True)
    for k, f in SFX.items():
        write_wav(os.path.join(directory, f"{k}.wav"), f())

def events(s, intensity):
    if intensity <= 0:
        return []
    ev = lambda t, kind, gain, end=False, ln=None: {"t": t, "kind": kind, "gain": gain * intensity, "end": end, "len": ln}
    out = [ev(s["title_t"], "boom", 1.0)]
    climax = s["act_starts"][2]
    out += [ev(climax, "riser", 0.7, True, min(3.0, climax - 0.2)), ev(climax, "boom", 0.8)]
    if s["body"] - climax >= 2.0:
        out.append(ev(s["body"], "riser", 0.6, True, 1.2))
    dense, act3 = intensity >= 0.35, 0
    for sl in s["slots"]:
        if sl["kind"] == "card":
            out.append(ev(sl["t"], "boom", 0.4))
        elif sl["kind"] == "stinger" and dense:
            out.append(ev(sl["t"], "hit", 0.6))
        elif sl["kind"] == "clip" and dense and sl["hit"]:
            act3 += 1
            if sl["dur"] >= 0.3 or act3 % 2 == 1:
                out.append(ev(sl["t"], "hit", 0.5))
        elif sl["kind"] == "clip" and dense and sl["whoosh"]:
            out.append(ev(sl["t"], "whoosh", 0.5))
    out.sort(key=lambda e: e["t"])
    return out

def _smooth(x):
    x = np.clip(x, 0, 1); return x * x * (3 - 2 * x)

def _curve(frames, windows, low, fade):
    g = np.ones(frames, np.float32)
    for s, e in windows:
        a, b = max(0, int((s - fade) * RATE)), min(frames, int((e + fade) * RATE) + 1)
        t = np.arange(a, b) / RATE
        w = _smooth((t - (s - fade)) / fade) * (1 - _smooth((t - e) / fade))
        g[a:b] = np.minimum(g[a:b], 1 - (1 - low) * w)
    return g

def _music_bed(a, sr, frames, end_at):
    st = _resample_stereo(a, sr)
    out = np.zeros((frames, 2), np.float32)
    last = min(frames, int(end_at * RATE))
    t = np.arange(last) / RATE
    k = (_smooth(t / 0.3) * (1 - _smooth((t - (end_at - 1.5)) / 1.5))).astype(np.float32)
    out[:last] = st[np.arange(last) % len(st)] * k[:, None]
    return out

def _synth_bed(s, frames, end_at):
    t = np.arange(frames) / RATE
    swell = 0.45 + 0.55 * np.minimum(t / (frames / RATE), 1)
    lfo = 0.6 + 0.4 * np.sin(2 * np.pi * 0.15 * t)
    x = ((0.16 * np.sin(2 * np.pi * 55 * t) + 0.10 * np.sin(2 * np.pi * 55.4 * t) + 0.07 * np.sin(2 * np.pi * 82.4 * t) * lfo) * swell).astype(np.float32)
    period = 60 / s["bpm"] if s["bpm"] > 0 else 0.5
    kt = np.arange(int(0.35 * RATE)) / RATE
    kick = (np.sin(2 * np.pi * np.cumsum(48 + 60 * np.exp(-kt * 25)) / RATE) * np.exp(-kt * 10) * 0.55).astype(np.float32)
    def place(tt, g):
        a = int(tt * RATE); b = min(frames, a + len(kick))
        if a < frames:
            x[a:b] += kick[:b - a] * g
    tt = max(0.0, s["beat_offset"])
    b1, b2 = s["act_starts"][1], s["act_starts"][2]
    while tt < s["body"]:
        if b1 <= tt < b2:
            place(tt, 0.8)
        elif tt >= b2:
            place(tt, 1.0); place(tt + period / 2, 0.6)
        elif tt >= 4.0:
            place(tt, 0.25)
        tt += period
    a, b = int(b2 * RATE), min(frames, int(s["body"] * RATE))
    if b > a:
        nz = _noise(b - a, 5)
        hs = nz - _onepole(nz, 0.5)
        x[a:b] += hs * 0.04 * (1 - ((t[a:b] * 2 / period) % 1)).astype(np.float32)
    k = np.where(t > end_at, 0.0, (1 - _smooth((t - (end_at - 1.5)) / 1.5)) * _smooth(t / 0.3)).astype(np.float32)
    return np.stack([x * k, np.concatenate([np.zeros(24, np.float32), x[:-24]]) * k], 1)

def render_mix(s, duck, music_path=None, sfx_dir=None, intensity=1.0, music_vol=0.8, duck_level=0.28, duck_fade=0.2):
    frames = math.ceil(s["total"] * RATE)
    end_at = s["title_t"] + s["title_dur"]
    if music_path:
        a, sr = read_wav(music_path)
        score = _music_bed(a, sr, frames, end_at)
    else:
        score = _synth_bed(s, frames, end_at)
    score *= (_curve(frames, duck, duck_level, duck_fade) * music_vol)[:, None]
    bank = load_bank(sfx_dir)
    for ev in events(s, intensity):
        snd = bank[ev["kind"]]
        take = len(snd) if ev["len"] is None else min(len(snd), int(ev["len"] * RATE))
        skip = len(snd) - take
        start = ev["t"] - 0.25 if ev["kind"] == "whoosh" else ev["t"] - take / RATE if ev["end"] else ev["t"]
        at = int(round(start * RATE))
        seg = snd[skip:skip + take].copy()
        if skip > 0:
            r = min(len(seg), int(0.15 * RATE)); seg[:r] *= np.linspace(0, 1, r)[:, None]
        a0, b0 = max(0, at), min(frames, at + take)
        if b0 > a0:
            score[a0:b0] += seg[a0 - at:b0 - at] * ev["gain"]
    sil = [(x["t"], x["t"] + x["dur"]) for x in s["slots"] if x["kind"] == "silence"]
    score *= _curve(frames, sil, 0.0, 0.01)[:, None]
    peak = float(np.abs(score).max())
    if peak > 0.98:
        score *= 0.98 / peak
    return score
