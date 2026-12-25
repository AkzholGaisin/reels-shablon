#!/usr/bin/env python3
"""Барлық стильге ортақ негіз: орта, бет табу, адамды фоннан бөлу, сөз уақыты, кадр кесу, рендер, обложка.
  negiz.py tekser                          не дайын, не жоқ
  negiz.py daiynda                         керегін орнату (сессияда бір рет)
  negiz.py kadrlar VIDEO [--n 12]          видеодан біркелкі кадрлар -> Раскадровка/<аты>_кадрлар.jpg
  negiz.py better  VIDEO                   обложкаға лайық 9 кадр -> Раскадровка/<аты>_обложка_таңдау.jpg
  negiz.py oblozhka VIDEO --t СЕК --title "Бір жол *түсті сөз*|екінші жол" [--tus "#FFE100"] [--px 150]
"""
import argparse, json, os, re, shutil, subprocess, sys
os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")
HERE = os.path.dirname(os.path.abspath(__file__)); SKILL = os.path.dirname(HERE)
W, H = 1080, 1920
FPS = int(os.environ.get("REELS_FPS", 30))
FONT = os.path.join(SKILL, "fonts", "Montserrat.ttf")
FACE_MODEL = os.path.join(SKILL, "models", "face_yunet.onnx")
CACHE = os.path.expanduser("~/.cache/reels-shablon")
SEG_MODEL = os.path.join(CACHE, "selfie_multiclass.tflite")
SEG_URL = "https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_multiclass_256x256/float32/latest/selfie_multiclass_256x256.tflite"
DIRS = {"src": "Видео", "sketch": "Раскадровка", "out": "Дайын"}
JUMYS = ".jumys"
# Instagram мен TikTok батырмалары жаппайтын рамка
SAFE_L, SAFE_R, SAFE_T, SAFE_B = 44, 1020, 240, 1600
LOW_Y, LOW_R = 1217, 915            # LOW_Y-тен төмен оң жақта батырмалар тұрады
SUB_CX, GAP = 540, 40
BET_HZ = 5                          # бет секундына неше рет ізделеді


# ------------------------------------------------------------ ұсақ құралдар
def die(m): print("ҚАТЕ: " + str(m)); sys.exit(1)
def clamp(v, a, b): return a if v < a else b if v > b else v
def ease(x): x = clamp(x, 0.0, 1.0); return x ** 2 * (3 - 2 * x)
def hex2rgb(h): return tuple(bytes.fromhex(h.strip().lstrip("#")))
def jload(p): return json.loads(open(p, encoding="utf-8").read())


def jsave(p, d):
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    open(p, "w", encoding="utf-8").write(json.dumps(d, ensure_ascii=False, indent=1))


def sh(cmd, **kw):
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw)
    if r.returncode: die("%s: %s" % (cmd[0], r.stderr.decode("utf-8", "ignore")[-600:]))
    return r.stdout


def stem(video): return os.path.splitext(os.path.basename(video))[0]


def workdir(video):
    """(аты, жұмыс папкасы)"""
    if not os.path.exists(video): die("файл жоқ: " + video)
    d = os.path.join(JUMYS, stem(video)); os.makedirs(d, exist_ok=True); return stem(video), d


def next_version(name):
    os.makedirs(DIRS["out"], exist_ok=True)
    old = [int(m.group(1)) for f in os.listdir(DIRS["out"]) for m in [re.fullmatch(re.escape(name) + r"_v(\d+)\.mp4", f)] if m]
    return os.path.join(DIRS["out"], "%s_v%d.mp4" % (name, max(old, default=0) + 1))


def disp(w):
    """экранға шығатын сөз: шетіндегі үтір-нүктесіз, бірақ ? мен ! қалады"""
    return re.sub(r"^[«\"“(]+|[»\"”).,;:…]+$", "", w) or w


# ------------------------------------------------------------ видеоны оқу
def probe(video):
    j = json.loads(sh(["ffprobe", "-v", "error", "-of", "json", "-show_streams", "-show_format", video]))
    v = next((s for s in j["streams"] if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")), None)
    if not v: return {"W": 0, "H": 0, "dur": float(j["format"].get("duration", 0)), "hdr": False, "audio": True, "fps": 0}
    turn = next((abs(int(x["rotation"])) for x in v.get("side_data_list", []) if "rotation" in x), abs(int(v.get("tags", {}).get("rotate", 0))))
    w, h = (v["height"], v["width"]) if turn in (90, 270) else (v["width"], v["height"])
    a, _, b = v.get("avg_frame_rate", "0/1").partition("/")
    return {"W": w, "H": h, "dur": float(j["format"].get("duration") or v.get("duration") or 0), "fps": round(float(a) / max(1.0, float(b or 1)), 2),
            "hdr": v.get("color_transfer") in ("smpte2084", "arib-std-b67"), "audio": any(s["codec_type"] == "audio" for s in j["streams"])}


def hdr_chain():
    """телефонның HDR түсін кәдімгі экран түсіне келтіру"""
    return "zscale=transfer=linear:npl=203,tonemap=mobius:desat=0,zscale=transfer=bt709:matrix=bt709:primaries=bt709:range=limited,format=yuv420p"


def vf(info, size, fps=None, extra=""):
    return ",".join(([hdr_chain()] if info.get("hdr") else []) + ["scale=%d:%d:flags=bicubic" % size] + (["fps=%s" % fps] if fps else []) + ([extra] if extra else []) + ["format=bgr24"])


def frames(video, info, size, fps=None, ss=0, t=None):
    """кадрларды бірінен соң бірі береді (BGR)"""
    import numpy as np
    w, h = size
    p = subprocess.Popen(["ffmpeg", "-v", "error"] + (["-ss", "%.3f" % ss] if ss else []) + ["-i", video] + (["-t", "%.3f" % t] if t else []) +
                         ["-an", "-vf", vf(info, size, fps), "-f", "rawvideo", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        while True:
            b = p.stdout.read(w * h * 3)
            if len(b) < w * h * 3: return
            yield np.frombuffer(b, np.uint8).reshape(h, w, 3)
    finally: p.kill(); p.stdout.close(); p.wait()


def grab(video, t, info, size=None):
    size = size or (info["W"] // 2 * 2, info["H"] // 2 * 2)
    return next(frames(video, info, size, ss=max(0, t), t=1), None)


# ------------------------------------------------------------ бет
def bet_tap(img, det=None, _d={}):
    """[(сол, төбе, оң, иек, сенім)] үлкенінен кішісіне"""
    import cv2
    h, w = img.shape[:2]; k = 480 / max(w, h); s = (max(32, int(w * k)), max(32, int(h * k)))
    if s not in _d: _d[s] = cv2.FaceDetectorYN.create(FACE_MODEL, "", s, .65, .3, 200)
    r = _d[s].detect(cv2.resize(img, s, interpolation=cv2.INTER_AREA))[1]
    out = [] if r is None else [(q[0] / k, q[1] / k, (q[0] + q[2]) / k, (q[1] + q[3]) / k, q[-1]) for q in r.astype(float)]
    return sorted(out, key=lambda q: (q[0] - q[2]) * (q[3] - q[1]))


def analyze_faces(video, info):
    """BET_HZ жиілікпен негізгі адамның беті немесе None. Бірнеше адам болса, алдыңғы кадрдағыға жақынын ұстайды."""
    k = 640 / max(info["W"], info["H"]); size = (int(info["W"] * k) // 2 * 2, int(info["H"] * k) // 2 * 2); z = info["W"] / size[0]
    out, last, lost = [], None, 0
    for f in frames(video, info, size, BET_HZ):
        c = bet_tap(f); pick = None
        if c:
            pick = c[0]
            if last and lost < BET_HZ:
                near = min(c, key=lambda q: abs(q[0] + q[2] - last[0] - last[2]) + abs(q[1] + q[3] - last[1] - last[3]))
                if (near[2] - near[0]) > .55 * (pick[2] - pick[0]): pick = near
        last, lost = (pick, 0) if pick else (last, lost + 1)
        out.append([round(v * z, 1) for v in pick[:4]] if pick else None)
    return out


class Geo:
    """Түсірілген кадрды 1080x1920 экранға келтіреді: бетті ортада ұстап қияды, жақындатады."""
    def __init__(self, info, edit=None):
        import numpy as np
        edit = edit or {}; self.np, self.W, self.H, self.faces = np, info["W"], info["H"], info.get("faces") or []
        self.s0 = max(W / self.W, H / self.H); self.pushes = edit.get("pushes", []); self.base = edit.get("base_zoom", 1.0)
        i = [k for k, f in enumerate(self.faces) if f]
        self.mid = None
        if i:
            c = np.array([[(self.faces[k][0] + self.faces[k][2]) / 2, (self.faces[k][1] + self.faces[k][3]) / 2] for k in i])
            x = np.arange(len(self.faces)); c = np.stack([np.interp(x, i, c[:, q]) for q in (0, 1)], 1)
            r = BET_HZ; g = np.hanning(2 * r + 3)[1:-1]; g /= g.sum()            # баяу еріп жүреді, кадр дірілдемейді
            self.mid = np.stack([np.convolve(np.pad(c[:, q], r, mode="edge"), g, "valid") for q in (0, 1)], 1)

    def center(self, t):
        if self.mid is None: return self.W / 2, self.H / 2
        x = clamp(t * BET_HZ, 0, len(self.mid) - 1); a = int(x); b = min(a + 1, len(self.mid) - 1); q = x - a
        return tuple(float(v) for v in self.mid[a] * (1 - q) + self.mid[b] * q)

    def zoom(self, t):
        z = self.base
        for p in self.pushes:                      # {"s","e","z"}: s-тен жақындап, e-ден кейін қайтады; "tez": бірден секіреді
            k = p.get("z", .06)
            if p.get("tez"): z += k if p["s"] <= t < p["e"] else 0
            else: z += k * ease((t - p["s"]) / .8) * (1 - ease((t - p["e"]) / .5))
        return z

    def view(self, t):
        """(сол жақ шеті, төбесі, масштаб) бастапқы видео координатасында"""
        z = self.zoom(t); s = self.s0 * z; w, h = W / s, H / s; x, y = self.center(t); y = self.H / 2 + (y - self.H / 2) * clamp((z - 1) * 8, 0, 1)
        return clamp(x - w / 2, 0, self.W - w), clamp(y - h / 2, 0, self.H - h), s

    def crop(self, src, t, k=1):
        """src — бастапқы кадр (кез келген өлшемде); k=2 болса 4K шығады"""
        import cv2
        x, y, s = self.view(t); q = src.shape[1] / self.W; m = s * k / q
        return cv2.warpAffine(src, self.np.float32([[m, 0, -x * q * m], [0, m, -y * q * m]]), (W * k, H * k),
                              flags=cv2.INTER_CUBIC if m > 1.4 else cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    def head(self, t):
        """экрандағы бас: (сол, төбе, оң, иек) шашымен қоса; жоқ болса None"""
        if not self.faces: return None
        n = int(round(clamp(t * BET_HZ, 0, len(self.faces) - 1)))
        f = next((self.faces[j] for d in range(3) for j in (n - d, n + d) if 0 <= j < len(self.faces) and self.faces[j]), None)
        if not f: return None
        x, y, s = self.view(t); w, h = f[2] - f[0], f[3] - f[1]
        return (f[0] - .2 * w - x) * s, (f[1] - .5 * h - y) * s, (f[2] + .2 * w - x) * s, (f[3] + .08 * h - y) * s

    def head_span(self, a, b):
        """осы аралықта бас алатын ең үлкен жер"""
        q = [h for h in (self.head(a + (b - a) * i / 5) for i in range(6)) if h]
        return (min(h[0] for h in q), min(h[1] for h in q), max(h[2] for h in q), max(h[3] for h in q)) if q else None


# ------------------------------------------------------------ адамды фоннан бөлу
class Adam:
    """Адамның маскасы 0..1 (256 px модель, шеті кадрдың өзіне қарап тазаланады)"""
    def __init__(self):
        if not os.path.exists(SEG_MODEL): die("адамды фоннан бөлетін модель жоқ, алдымен: negiz.py daiynda")
        import numpy as np
        from ai_edge_litert.interpreter import Interpreter
        q, z = os.dup(2), os.open(os.devnull, os.O_WRONLY); os.dup2(z, 2)
        try: self.m = Interpreter(SEG_MODEL, num_threads=os.cpu_count() or 2); self.m.allocate_tensors()
        finally: os.dup2(q, 2); os.close(q); os.close(z)
        self.i, self.o, self.np = self.m.get_input_details()[0]["index"], self.m.get_output_details()[0]["index"], np

    def raw(self, bgr):
        import cv2
        np, (h, w) = self.np, bgr.shape[:2]; k = 256 / max(h, w); a, b = max(1, round(w * k)), max(1, round(h * k)); X, Y = (256 - a) // 2, (256 - b) // 2
        q = np.full((256, 256, 3), 128, np.uint8); q[Y:Y + b, X:X + a] = cv2.resize(bgr, (a, b), interpolation=cv2.INTER_AREA)      # пішімі бұзылмай, шаршы ішіне
        self.m.set_tensor(self.i, q[None, :, :, ::-1].astype(np.float32) / 255); self.m.invoke(); y = self.m.get_tensor(self.o)[0]
        if y.min() < 0 or y.max() > 1.001: y = np.exp(y - y.max(-1, keepdims=True)); y /= y.sum(-1, keepdims=True)
        m = np.clip((.92 - y[Y:Y + b, X:X + a, 0]) / .84, 0, 1)                   # 0-класс — фон
        c, _ = cv2.findContours((m > .5).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)      # ішіндегі тесіктер толады, бөлек дақтар алынады
        z = np.zeros_like(m); big = max([cv2.contourArea(v) for v in c], default=0); cv2.drawContours(z, [v for v in c if cv2.contourArea(v) > .12 * big], -1, 1.0, -1)
        return np.maximum(m * cv2.dilate(z, np.ones((7, 7))), cv2.erode(z, np.ones((3, 3))))

    def mask(self, bgr):
        import cv2
        np = self.np; h, w = bgr.shape[:2]; a = self.raw(bgr); k = 4
        # жол көрсеткіш сүзгі: масканың шеті шаш пен киімнің шын шетіне жабысады
        g = cv2.cvtColor(cv2.resize(bgr, (w // k, h // k), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32) / 255
        p = cv2.resize(a, (w // k, h // k), interpolation=cv2.INTER_CUBIC); r = (13, 13); B = lambda v: cv2.blur(v, r)
        mg, mp = B(g), B(p); c = (B(g * p) - mg * mp) / (B(g * g) - mg * mg + 1e-3); d = mp - c * mg
        return np.clip(cv2.resize(B(c) * g + B(d), (w, h), interpolation=cv2.INTER_LINEAR), 0, 1)


def adam(_c=[]):
    if not _c: _c.append(Adam())
    return _c[0]


# ------------------------------------------------------------ сөздің уақыты
def _n(w): return re.sub(r"\W", "", w.lower())


def align(user, heard):
    """Дұрыс жазылған мәтін мен модель естіген сөздерді қатар қойып, уақытты көшіреді. -> (сөздер, сәйкестік 0..1)"""
    import difflib, numpy as np
    A, B = [_n(u["w"]) for u in user], [_n(h["w"]) for h in heard]; n, m = len(A), len(B)
    if not m: return spread(user, [[0, .35 * n]]), 0.0
    S = np.zeros((n, m)); memo = {}
    for i, a in enumerate(A):
        for j in range(max(0, int(i * m / n) - 60), min(m, int(i * m / n) + 60)):
            k = (a, B[j]); S[i, j] = memo[k] if k in memo else memo.setdefault(k, 1.0 if a == B[j] else difflib.SequenceMatcher(None, a, B[j], False).ratio())
    D = np.zeros((n + 1, m + 1)); P = np.zeros((n + 1, m + 1), int)          # ең жақсы қатар қою (реті бұзылмайды)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            q = S[i - 1, j - 1]; c = (D[i - 1, j - 1] + (q - .35 if q >= .5 else -1), D[i - 1, j], D[i, j - 1]); P[i, j] = int(np.argmax(c)); D[i, j] = c[P[i, j]]
    t, good, i, j = [None] * n, 0, n, m
    while i and j:
        if P[i, j] == 0: t[i - 1] = (heard[j - 1]["s"], heard[j - 1]["e"]); good += S[i - 1, j - 1] >= .6; i, j = i - 1, j - 1
        elif P[i, j] == 1: i -= 1
        else: j -= 1
    i = 0
    while i < n:                                    # естілмеген сөздер көрші сөздердің арасына әріп санымен бөлінеді
        if t[i]: i += 1; continue
        k = i
        while k < n and not t[k]: k += 1
        a = t[i - 1][1] if i else max(0, (t[k][0] if k < n else heard[0]["s"]) - .3 * (k - i)); b = t[k][0] if k < n else max(heard[-1]["e"], a + .3 * (k - i))
        b = max(b, a + .06 * (k - i)); L = [len(x) + 2 for x in A[i:k]]; s = a
        for q, l in zip(range(i, k), L): e = s + (b - a) * l / sum(L); t[q] = (s, e); s = e
        i = k
    out, last = [], 0.0
    for u, (s, e) in zip(user, t): s = max(s, last); e = max(e, s + .05); last = s + .02; out.append(dict(u, s=round(s, 3), e=round(e, 3)))
    return out, good / n


def dauys_bar(video, dur, db=-34):
    """сөйлеп тұрған аралықтар (модельсіз, дыбыс қаттылығымен)"""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", video, "-vn", "-af", "silencedetect=n=%ddB:d=0.3" % db, "-f", "null", "-"], stderr=subprocess.PIPE).stderr.decode("utf-8", "ignore")
    q = [(float(b), a == "end") for a, b in re.findall(r"silence_(start|end): (-?[\d.]+)", r)]; out, t = [], 0.0
    for x, end in q + [(dur, False)]:
        if end: t = x
        elif x - t > .12: out.append([round(max(0, t), 3), round(x, 3)]); t = dur
    return out or [[0, dur]]


def spread(user, spans):
    """Модель болмаса: сөздер дауыс бар аралықтарға әріп санымен таратылады. Сөйлемнің соңы үзіліске дәл келуге тырысады."""
    L = [len(_n(u["w"])) + 1.5 + (1.5 if re.search(r"[.!?…]$", u["w"]) or u.get("brk") else 0) for u in user]
    T = sum(b - a for a, b in spans); k = T / max(1, sum(L)); ends, x = [], 0.0
    for a, b in spans: x += b - a; ends.append(x)
    brk, x = [0.0], 0.0                             # әр аралықтың соңына ең жақын сөйлем соңын табамыз
    cand = []
    for i, u in enumerate(user):
        x += L[i] * k
        if re.search(r"[.!?…,]$", u["w"]) or u.get("brk"): cand.append((x, i + 1))
    cut = [0]
    for e in ends[:-1]:
        c = [q for q in cand if q[1] > cut[-1] and abs(q[0] - e) < 1.2]
        cut.append(min(c, key=lambda q: abs(q[0] - e))[1] if c else next((i + 1 for i in range(cut[-1], len(L)) if sum(L[:i + 1]) * k >= e - .1), len(L)))
    cut.append(len(L)); out = []
    for (a, b), i, j in zip(spans, cut, cut[1:]):
        s = a; q = sum(L[i:j]) or 1
        for u, l in zip(user[i:j], L[i:j]): e = s + (b - a) * l / q; out.append(dict(u, s=round(s, 3), e=round(e - .02, 3))); s = e
    return out


def prep(video, user, lang="kk"):
    """Стильдердің ортақ бірінші қадамы: бет, сөз уақыты -> .jumys/<аты>/data.json"""
    name, wd = workdir(video); info = probe(video)
    if not info["W"]: die("бұл видео емес")
    print("%dx%d, %.1f с%s" % (info["W"], info["H"], info["dur"], ", HDR" if info["hdr"] else ""), flush=True)
    info["faces"] = analyze_faces(video, info); print("бет: %d%% кадрда" % (100 * sum(1 for f in info["faces"] if f) / max(1, len(info["faces"]))), flush=True)
    if not user: die("мәтін бос")
    heard = None
    if info["audio"]:
        sys.path.insert(0, os.path.join(os.path.dirname(SKILL), "sozder", "scripts")); import sozder
        heard = sozder.uaqyt(video, lang)
    if heard: ws, q = align(user, heard); print("мәтін дауыспен %d%% сәйкес келді%s" % (100 * q, "" if q >= .7 else " — ЕСКЕРТУ: мәтін басқа, не уақыты жуық"))
    else: ws, q = spread(user, dauys_bar(video, info["dur"])), 0; print("ЕСКЕРТУ: сөз танитын модель жоқ, уақыт үзілістерге қарап ЖУЫҚ қойылды. Раскадровканы мұқият қара.")
    info.update(words=ws, match=round(q, 2)); jsave(os.path.join(wd, "data.json"), info); return info


# ------------------------------------------------------------ рендер
def encoder(out, fps, audio=None, size=(W, H), t=None, small=False, crf=18):
    return subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", "%dx%d" % size, "-r", str(fps), "-i", "-"] + (["-i", audio, "-map", "0:v", "-map", "1:a?"] if audio else []) +
                            (["-t", "%.3f" % t] if t else []) + (["-vf", "scale=540:-2"] if small else []) + ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-pix_fmt", "yuv420p", "-color_primaries", "bt709",
                             "-color_trc", "bt709", "-colorspace", "bt709", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out], stdin=subprocess.PIPE)


def render(video, info, geo, draw, out, sek=None, small=False):
    """әр кадрды draw(экран кадры, уақыт) арқылы өткізеді; дыбыс сол күйі"""
    k = min(1.15, max(1.0, 1 / geo.s0)) * geo.s0; size = (int(info["W"] * k) // 2 * 2, int(info["H"] * k) // 2 * 2); n = int(min(sek or 1e9, info["dur"]) * FPS)
    p = encoder(out, FPS, video if info["audio"] else None, t=n / FPS, small=small); i, last = 0, None
    for f in frames(video, info, size, FPS):
        if i >= n: break
        last = draw(geo.crop(f, i / FPS), i / FPS); p.stdin.write(last.tobytes()); i += 1
        if i % (FPS * 10) == 0: print("  %d/%d с" % (i // FPS, n // FPS), flush=True)
    while last is not None and i < n: p.stdin.write(last.tobytes()); i += 1
    p.stdin.close()
    if p.wait() or last is None: die("видео жазылмады")


def syidyr(path, max_mb):
    """файл тым ауыр болса, көрсетілген МБ-қа сыйдырады"""
    mb = os.path.getsize(path) / 1e6
    if max_mb and mb > max_mb:
        d = probe(path)["dur"]; br = int(max_mb * 7.4e6 / d - 192e3); q = path + ".tmp.mp4"
        sh(["ffmpeg", "-v", "error", "-y", "-i", path, "-c:v", "libx264", "-preset", "veryfast", "-b:v", str(br), "-maxrate", str(br), "-bufsize", str(br * 2), "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", q]); os.replace(q, path)
        mb = os.path.getsize(path) / 1e6
    return mb


# ------------------------------------------------------------ суреттер парағы
def font(px, wt=800, path=None, _f={}):
    from PIL import ImageFont
    k = (path or FONT, px, wt)
    if k not in _f:
        _f[k] = ImageFont.truetype(k[0], px)
        try: _f[k].set_variation_by_axes([wt])
        except OSError: pass
    return _f[k]


def sheet(fr, labels, out, col=None, w=300):
    """кадрларды жазуымен бір суретке жинайды"""
    from PIL import Image, ImageDraw
    n = len(fr); col = col or min(6, max(1, n)); r0 = fr[0].shape[0] / fr[0].shape[1]; h = int(w * r0); g, t = 12, 40; row = -(-n // col)
    im = Image.new("RGB", (g + col * (w + g), g + row * (h + t + g)), (24, 24, 27)); d = ImageDraw.Draw(im)
    for i, (f, s) in enumerate(zip(fr, labels)):
        x, y = g + i % col * (w + g), g + i // col * (h + t + g); im.paste(Image.fromarray(f[:, :, ::-1].copy()).resize((w, h), Image.LANCZOS), (x, y))
        px = 21
        while font(px, 600).getlength(s) > w and px > 11: px -= 1
        d.text((x + 2, y + h + 6), s, font=font(px, 600), fill=(235, 235, 235))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True); im.save(out, quality=88); return out


# ------------------------------------------------------------ командалар
EMOJI = ("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf", os.path.join(CACHE, "NotoColorEmoji.ttf"))


def cmd_tekser(a):
    bad = [b for b in ("ffmpeg", "ffprobe") if not shutil.which(b)]
    for m in ("numpy", "PIL", "cv2", "ai_edge_litert", "faster_whisper"):
        if subprocess.run([sys.executable, "-c", "import " + m], stderr=subprocess.DEVNULL).returncode: bad.append("python: " + m)
    if not os.path.exists(SEG_MODEL): bad.append("адам маскасы моделі")
    if not any(map(os.path.exists, EMOJI)): bad.append("эмодзи қарпі")
    print("БӘРІ ДАЙЫН" if not bad else "ЖОҚ: " + ", ".join(bad) + "\nіске қос: negiz.py daiynda"); return not bad


def cmd_daiynda(a):
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        subprocess.run("(apt-get install -y -qq ffmpeg || (apt-get update -qq && apt-get install -y -qq ffmpeg)) >/dev/null 2>&1", shell=True)
    pk = ["numpy", "pillow", "opencv-python-headless", "ai-edge-litert", "faster-whisper"]; pip = [sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", "--root-user-action=ignore"]
    if subprocess.run(pip + ["--break-system-packages"] + pk, stderr=subprocess.DEVNULL).returncode: subprocess.run(pip + pk)
    os.makedirs(CACHE, exist_ok=True)
    if not os.path.exists(SEG_MODEL):
        if subprocess.run(["curl", "-sfL", "--retry", "3", "-o", SEG_MODEL + ".part", SEG_URL]).returncode == 0: os.replace(SEG_MODEL + ".part", SEG_MODEL)
    if not any(map(os.path.exists, EMOJI)): subprocess.run("apt-get install -y -qq fonts-noto-color-emoji >/dev/null 2>&1", shell=True)
    if not cmd_tekser(a): sys.exit(1)


def cmd_kadrlar(a):
    name, _ = workdir(a.video); info = probe(a.video); T = [info["dur"] * (i + .5) / a.n for i in range(a.n)]
    k = 540 / info["W"]; F = [(t, grab(a.video, t, info, (540, int(info["H"] * k) // 2 * 2))) for t in T]; F = [(t, f) for t, f in F if f is not None]
    print(sheet([f for _, f in F], ["%.1f с" % t for t, _ in F], os.path.join(DIRS["sketch"], name + "_кадрлар.jpg")))


def cmd_better(a):
    """анық, беті үлкен, жарық кадрлар; бір-бірінен алыс"""
    import cv2, numpy as np
    name, _ = workdir(a.video); info = probe(a.video); k = 540 / info["W"]; size = (540, int(info["H"] * k) // 2 * 2); L = []
    for i, f in enumerate(frames(a.video, info, size, 3)):
        b = bet_tap(f)
        if not b: continue
        q = b[0]; c = cv2.cvtColor(f[max(0, int(q[1])):int(q[3]), max(0, int(q[0])):int(q[2])], cv2.COLOR_BGR2GRAY)
        if c.size: L.append((cv2.Laplacian(cv2.resize(c, (128, 128)), cv2.CV_64F).var() * (1 - abs(c.mean() / 255 - .55)), i / 3, f.copy()))
    if not L: die("бет табылмады, кадрды өзің таңда: negiz.py kadrlar")
    pick = []
    for s, t, f in sorted(L, key=lambda x: -x[0]):
        if all(abs(t - p[0]) > info["dur"] / 14 for p in pick): pick.append((t, f))
        if len(pick) == 9: break
    pick.sort(key=lambda p: p[0]); print(sheet([f for _, f in pick], ["№%d  %.1f с" % (i + 1, t) for i, (t, _) in enumerate(pick)], os.path.join(DIRS["sketch"], name + "_обложка_таңдау.jpg"), col=3, w=420))


def cmd_oblozhka(a):
    """1080x1920; негізгі мәтін профиль торында (3:4) да толық көрінеді"""
    import cv2, numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    name, _ = workdir(a.video); info = probe(a.video); f = grab(a.video, a.t, info)
    if f is None: die("бұл секундта кадр жоқ")
    b = bet_tap(f); info["faces"] = [list(b[0][:4])] if b else []; geo = Geo(info, {"base_zoom": a.zoom}); im = geo.crop(f, 0).astype(np.float32)
    im = np.clip((im - 128) * 1.07 + 130, 0, 255); y = np.linspace(0, 1, H, dtype=np.float32)
    hd = geo.head(0); low = not hd or hd[3] < 1230 or hd[1] < 640          # жазу бет астына, орын болмаса төбесіне
    im *= (1 - .72 * np.clip((y - .48) / .34, 0, 1) if low else 1 - .72 * np.clip((.5 - y) / .34, 0, 1))[:, None, None]
    pic = Image.fromarray(im.astype(np.uint8)[:, :, ::-1]).convert("RGBA"); acc = hex2rgb(a.tus); L = []
    for l in a.title.upper().split("|"):
        w = [(s, i % 2) for i, p in enumerate(l.split("*")) for s in p.split()]; px = a.px
        while font(px, 900).getlength(" ".join(s for s, _ in w)) > 920 and px > 50: px -= 2
        L.append((w, px))
    hh = sum(int(p * 1.08) for _, p in L); top = clamp((hd[3] + 60 if hd else 1150), 900, 1640 - hh) if low else max(270, 300)
    lay = Image.new("RGBA", (W, H)); d = ImageDraw.Draw(lay); Y = top
    for w, px in L:
        fn = font(px, 900); x = (W - fn.getlength(" ".join(s for s, _ in w))) / 2
        for s, k in w: d.text((x, Y + px * .95), s, font=fn, fill=(acc if k else (255, 255, 255)) + (255,), anchor="ls"); x += fn.getlength(s + " ")
        Y += int(px * 1.08)
    s = Image.new("RGBA", (W, H)); s.putalpha(lay.getchannel("A").filter(ImageFilter.GaussianBlur(16)).point(lambda v: int(v * .75))); pic.alpha_composite(s); pic.alpha_composite(lay)
    out = os.path.join(DIRS["out"], name + "_обложка.jpg"); os.makedirs(DIRS["out"], exist_ok=True); pic.convert("RGB").save(out, quality=94); print("ОБЛОЖКА: " + out)
    if hd and low and top < hd[3]: print("ЕСКЕРТУ: жазу бетке тиеді, басқа кадр ал не мәтінді қысқарт")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest="c", required=True)
    s.add_parser("tekser"); s.add_parser("daiynda"); q = s.add_parser("kadrlar"); q.add_argument("video"); q.add_argument("--n", type=int, default=12); s.add_parser("better").add_argument("video")
    q = s.add_parser("oblozhka"); q.add_argument("video"); q.add_argument("--t", type=float, required=True); q.add_argument("--title", required=True); q.add_argument("--tus", default="#FFE100"); q.add_argument("--px", type=int, default=150); q.add_argument("--zoom", type=float, default=1.0)
    a = p.parse_args(); r = {"tekser": cmd_tekser, "daiynda": cmd_daiynda, "kadrlar": cmd_kadrlar, "better": cmd_better, "oblozhka": cmd_oblozhka}[a.c](a)
    if a.c == "tekser" and not r: sys.exit(1)


if __name__ == "__main__": main()
