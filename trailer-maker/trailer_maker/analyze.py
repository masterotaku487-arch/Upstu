"""Motor 1 e 2: análise do vídeo e detecção de cenas (OpenCV + FFmpeg, sem modelos)."""
import os, subprocess
import cv2, numpy as np
from .media import probe, need
from .scoring import score_scenes, attach_dialogue

W, H, FPS, WIN = 160, 90, 4, 0.25
FACE_W, FACE_H, FACE_FPS = 480, 270, 2
VERSION = 2   # sobe quando a análise ganha campos novos: o cache antigo é refeito
HERE = os.path.dirname(os.path.abspath(__file__))

def video_features(path, dur, progress=None):
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", path, "-an", "-sn", "-vf", f"fps={FPS},scale={W}:{H}:flags=area",
                          "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    n, prev, ph, i = W * H * 3, None, None, 0
    F = {k: [] for k in ("luma", "diff", "hdiff", "sharp", "sat", "sig", "flow", "contrast", "burst")}
    pg = None
    while True:
        b = p.stdout.read(n)
        if len(b) < n:
            break
        f = np.frombuffer(b, np.uint8).reshape(H, W, 3)
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV)
        h = cv2.calcHist([hsv], [0, 1], None, [12, 4], [0, 180, 0, 256]).flatten()
        h /= h.sum() + 1e-9
        gi = g.astype(np.int16)
        F["luma"].append(g.mean() / 255); F["sat"].append(hsv[..., 1].mean() / 255)
        F["contrast"].append(float(g.std() / 128)); F["burst"].append(float((g > 235).mean()))
        if pg is None:  # fluxo óptico (Farneback) entre quadros vizinhos: movimento de câmera e de lutas
            F["flow"].append(0.0)
        else:
            fl = cv2.calcOpticalFlowFarneback(pg, g, None, 0.5, 2, 9, 2, 5, 1.1, 0)
            F["flow"].append(float(np.hypot(fl[..., 0], fl[..., 1]).mean() / W))
        pg = g
        F["sharp"].append(float(cv2.Laplacian(g, cv2.CV_32F).var()))
        F["diff"].append(0.0 if prev is None else float(np.abs(gi - prev).mean() / 255))
        F["hdiff"].append(0.0 if ph is None else float(np.abs(h - ph).sum()))
        F["sig"].append(h); prev, ph, i = gi, h, i + 1
        if progress and i % 100 == 0:
            progress(min(0.99, i / FPS / max(dur, 1)))
    p.wait()
    return {k: np.array(v) for k, v in F.items()}

def face_cascade():
    """Detector de rosto: TRAILER_FACE_CASCADE, models/lbpcascade_animeface.xml (anime) ou o Haar do OpenCV."""
    cands = [os.environ.get("TRAILER_FACE_CASCADE", ""), os.path.join(HERE, "models", "lbpcascade_animeface.xml")]
    base = getattr(getattr(cv2, "data", None), "haarcascades", "")
    cands += [os.path.join(base, n) for n in ("haarcascade_frontalface_default.xml", "haarcascade_frontalface_alt2.xml")]
    for c in cands:
        if c and os.path.isfile(c):
            cc = cv2.CascadeClassifier(c)
            if not cc.empty():
                return cc
    return None

def face_features(path, dur, progress=None):
    """Tamanho do maior rosto (fração do quadro) a cada 0,5 s. Lista vazia se não há detector."""
    cc = face_cascade()
    if cc is None:
        return None
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", path, "-an", "-sn", "-vf", f"fps={FACE_FPS},scale={FACE_W}:{FACE_H}:flags=area",
                          "-f", "rawvideo", "-pix_fmt", "gray", "-"], stdout=subprocess.PIPE)
    n, out, i = FACE_W * FACE_H, [], 0
    while True:
        b = p.stdout.read(n)
        if len(b) < n:
            break
        g = cv2.equalizeHist(np.frombuffer(b, np.uint8).reshape(FACE_H, FACE_W))
        r = cc.detectMultiScale(g, 1.1, 5, minSize=(int(FACE_H * .14), int(FACE_H * .14)))
        out.append(max([(w * h) / n for (_, _, w, h) in r], default=0.0)); i += 1
        if progress and i % 100 == 0:
            progress(min(0.99, i / FACE_FPS / max(dur, 1)))
    p.wait()
    return np.array(out)

def audio_rms(path, dur, has_audio, sr=16000):
    if not has_audio:
        return np.zeros(int(dur / WIN) + 1)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
                         capture_output=True).stdout
    a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    n = int(sr * WIN)
    m = len(a) // n
    if m == 0:
        return np.zeros(int(dur / WIN) + 1)
    rms = np.sqrt((a[: m * n].reshape(m, n) ** 2).mean(1))
    return np.clip((20 * np.log10(rms + 1e-5) + 60) / 60, 0, 1)  # 0 = -60 dB, 1 = 0 dB

def detect_scenes(F, min_len=1.0):
    sc = F["hdiff"] + 2 * F["diff"]
    if len(sc) < 3:
        return [0, len(sc)]
    med = np.median(sc); mad = np.median(np.abs(sc - med)) + 1e-6
    thr = max(0.35, med + 6 * 1.4826 * mad)
    cuts, last = [], 0
    for i in range(1, len(sc) - 1):
        if sc[i] >= thr and sc[i] >= sc[i - 1] and sc[i] >= sc[i + 1] and (i - last) >= min_len * FPS:
            cuts.append(i); last = i
    return [0] + cuts + [len(sc)]

def analyze(path, progress=None):
    need("ffmpeg", "ffprobe")
    info = probe(path)
    dur = info["duration"]
    F = video_features(path, dur, lambda x: progress and progress(x * 0.7, "Analisando imagens e movimento"))
    if progress:
        progress(0.72, "Procurando rostos (closes)")
    faces = face_features(path, dur, lambda x: progress and progress(0.72 + x * 0.16, "Procurando rostos (closes)"))
    if progress:
        progress(0.9, "Analisando áudio")
    rms = audio_rms(path, dur, info["audio"])
    b = detect_scenes(F)
    starts = np.array([b[i] / FPS for i in range(len(b) - 1)])
    scenes = []
    for k in range(len(b) - 1):
        a, e = b[k], b[k + 1]
        t0, t1 = a / FPS, min(dur, e / FPS)
        d = F["diff"][a + 1: e] if e - a > 1 else np.zeros(1)
        r = rms[int(t0 / WIN): int(t1 / WIN) + 1]
        r = r if len(r) else np.zeros(1)
        th = max(1, len(r) // 3)
        fl = F["flow"][a + 1: e] if e - a > 1 else np.zeros(1)
        fc = np.zeros(1) if faces is None else faces[int(t0 * FACE_FPS): max(int(t1 * FACE_FPS), int(t0 * FACE_FPS) + 1)]
        fc = fc if len(fc) else np.zeros(1)
        scenes.append({"id": k, "start": round(t0, 2), "end": round(t1, 2), "dur": round(t1 - t0, 2),
                       "motion": float(d.mean()), "flow": float(fl.mean()), "flow_peak": float(np.percentile(fl, 90)),
                       "contrast": float(F["contrast"][a:e].mean()), "burst": float(F["burst"][a:e].max()),
                       "face": float(fc.max()), "face_mean": float(fc.mean()), "luma": float(F["luma"][a:e].mean()), "sharp": float(F["sharp"][a:e].mean()),
                       "sat": float(F["sat"][a:e].mean()), "rms_peak": float(r.max()), "rms_mean": float(r.mean()),
                       "rms_dyn": float(r.std()), "rise": float(max(0, r[-th:].mean() - r[:th].mean())),
                       "pace": int(((starts > (t0 + t1) / 2 - 5) & (starts < (t0 + t1) / 2 + 5)).sum()),
                       "sig": [round(float(x), 3) for x in F["sig"][a:e].mean(0)]})
    an = {"version": VERSION, "faces": faces is not None, "source": path, "duration": dur, "info": info, "fps": FPS, "win": WIN, "scenes": scenes,
          "diff": [round(float(x), 4) for x in F["diff"]], "segments": []}
    apply_transcript(an, [])
    if progress:
        progress(1.0, "Análise pronta")
    return an

def apply_transcript(an, segments):
    an["segments"] = segments
    attach_dialogue(an["scenes"], segments)
    score_scenes(an["scenes"])
