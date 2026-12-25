#!/usr/bin/env python3
"""«Сыйлық» стилі: бастың АРТЫНДАҒЫ ірі ақ + қиғаш serif түсті жазу, жылжып бұлдырап кіретін жолдар, жарқыл, баяу камера, SFX, музыка.
  syilyq.py setup
  syilyq.py prep VIDEO --text ФАЙЛ [--lang kk]     сөз уақыты, бет (паузасы кесілген таза видео)
  syilyq.py plan VIDEO [--accent "#1F5C4A"] [--keep]   -> .jumys/<аты>/syilyq.json
  syilyq.py raskadrovka VIDEO                      -> Раскадровка/<аты>_раскадровка_N.jpg
  syilyq.py render VIDEO [--ulgi --sek 12] [--k4] [--max-mb 90]
Мәтіндегі белгілер: *түсті serif*  +үлкен ақ+  _қиғаш кіші_  ^соңына дейін тұратын сөз^  / — төменгі қабатқа өту  | — фразаны бөлу"""
import argparse, colorsys, os, re, shutil, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); SKILL = os.path.dirname(HERE); SK = os.path.dirname(SKILL)
sys.path[:0] = [os.path.join(SK, d, "scripts") for d in ("negiz", "sozder", "nalozhenie", "muzyka")]
import negiz as M
W, H, FPS = M.W, M.H, M.FPS
K = 1                                   # 2 = 4K; орналасу әрқашан 1080x1920 бойынша
ACCENT = "#1F5C4A"
KINDS = {"*": "acc", "+": "big", "_": "ital", "^": "pin"}
FONTS = {"thin": "InterDisplay-SemiBold.otf", "big": "InterDisplay-Bold.otf", "ital": "InterDisplay-MediumItalic.otf", "acc": "NotoSerifDisplay-BoldItalic.ttf"}
SIZE = {"thin": (78, 44), "ital": (72, 44), "big": (250, 80), "acc": (270, 90)}   # ең үлкен, ең кіші
TRACK = {"thin": -.03, "ital": -.03, "big": -.045, "acc": -.01}
IN, OUT = .24, .17                      # кіру, шығу ұзақтығы


# ------------------------------------------------------------ мәтін -> фразалар
def read_text(path):
    out = []
    for m in re.finditer(r"([*+_^])([^*+_^]+)\1|([|/])|([^\s|/*+_^]+)", open(path, encoding="utf-8").read()):
        if m.group(3):
            if out: out[-1]["brk" if m.group(3) == "|" else "low"] = True
            continue
        k = KINDS[m.group(1)] if m.group(1) else "thin"
        for i, w in enumerate((m.group(2) or m.group(4)).split()):
            if out and not re.search(r"\w", w): out[-1]["w"] += w; continue
            out.append({"w": w, "a": k})
            if k != "thin": out[-1]["g"] = i
    return out


def cmd_prep(a): M.prep(a.video, read_text(a.text), a.lang)


def phrases_of(words):
    """фраза = жоғарғы (бас артында) + төменгі (алдында) блок; блок = 0–2 кіші жол + бір үлкен жол"""
    out, blk, prev = [], {"top": [], "low": []}, None; side = "top"
    def close():
        nonlocal side, blk
        L = blk["top"] + blk["low"]
        if L:
            # үлкен сөзі жоқ блок бастың артында жоғалып кетеді — алдыға, төменге түседі
            if not any(l["k"] in ("big", "acc", "pin") for l in blk["top"]): blk = {"top": [], "low": blk["top"] + blk["low"]}
            # төменге екі кіші жолдан артық жиналса — бөлек фразаларға
            low = blk["low"]; n = next((i for i, l in enumerate(low) if l["k"] in ("big", "acc", "pin")), len(low))
            while not blk["top"] and n > 2:
                q, low, n = low[:2], low[2:], n - 2; out.append({"s": q[0]["words"][0]["s"], "e": q[-1]["words"][-1]["e"], "top": [], "low": q})
            blk["low"] = low; L = blk["top"] + low
            if L: out.append({"s": L[0]["words"][0]["s"], "e": L[-1]["words"][-1]["e"], **blk})
        blk, side = {"top": [], "low": []}, "top"
    for w in words:
        k, it = w["a"] or "thin", {"w": M.disp(w["w"]), "s": w["s"], "e": w["e"]}
        lo = prev and prev.get("low")            # / белгісі: үзіліс болса да сол фразаның төменгі қабаты
        if prev and (prev.get("brk") or w["s"] - prev["e"] > (1.5 if lo else .6) or not lo and re.search(r"(?<!\.\w)[.!?…]$", prev["w"])): close()
        elif lo and side == "top" and blk["top"]: side = "low"
        prev = w; B = blk[side]; big = k in ("big", "acc", "pin")
        if B and B[-1]["k"] == k and (w.get("g") or (not big and sum(len(x["w"]) + 1 for x in B[-1]["words"]) + len(it["w"]) <= 18)): B[-1]["words"].append(it); continue
        full = any(l["k"] in ("big", "acc", "pin") for l in B) or (not big and len(B) == 2)
        if full:
            if side == "top": side = "low"
            else: close()
            B = blk[side]
        B.append({"k": k, "words": [it]})
    close()
    for x, y in zip(out, out[1:] + [None]): x["e"] = round(min(x["e"] + .7, y["s"] - .04 if y else 1e9), 3)
    return out


def tm(v, words):
    if isinstance(v, (int, float)): return float(v)
    m = re.fullmatch(r"@(\d+)(e?)([+-][\d.]+)?", v.replace(" ", ""))
    if not m or not 1 <= int(m.group(1)) <= len(words): M.die("уақыт дұрыс емес: %r (мысалы 12.5, \"@17\", \"@17e+0.2\")" % v)
    return words[int(m.group(1)) - 1]["e" if m.group(2) else "s"] + float(m.group(3) or 0)


def cmd_plan(a):
    name, wd = M.workdir(a.video); dp, ep = os.path.join(wd, "data.json"), os.path.join(wd, "syilyq.json")
    if not os.path.exists(dp): M.die("алдымен prep")
    info = M.jload(dp); keep = a.keep and os.path.exists(ep)
    ed = M.jload(ep) if os.path.exists(ep) else {"accent": ACCENT, "camera": "auto", "flashes": [], "broll": [], "sfx": [], "music": None}
    if not keep: ed["phrases"] = phrases_of(info["words"])
    if a.accent: ed["accent"] = a.accent
    M.jsave(ep, ed)
    print("СӨЗДЕР (нөмірі @N болып уақытқа қойылады):")
    for i in range(0, len(info["words"]), 8): print("  " + "  ".join("%d:%s(%.1f)" % (i + j + 1, w["w"], w["s"]) for j, w in enumerate(info["words"][i:i + 8])))
    P, _ = resolve(a.video); mk = {v: k for k, v in KINDS.items()}
    f = lambda L: " · ".join(mk.get(l["k"], "") + " ".join(w["w"] for w in l["words"]) + mk.get(l["k"], "") for l in L) or "—"
    print("ФРАЗАЛАР (бас артында / алдында):")
    for i, p in enumerate(P["phrases"]): print("%2d %6.1f–%.1f  %s  /  %s" % (i + 1, p["s"], p["e"], f(p["top"]), f(p["low"])))


# ------------------------------------------------------------ камера
class Geo(M.Geo):
    """баяу камера: басында алыстайды, сосын әр планда баяу жақындайды"""
    segs = ()
    def zoom(self, t):
        for s, e, a, b in self.segs:
            if s <= t < e:
                q = (t - s) / (e - s); return a + (b - a) * (1 - (1 - q) ** 2 if a > b else q)
        return 1.0

    def view(self, t):
        z = self.zoom(t); S = self.s0 * z; cx, cy = self.center(t); cy = self.H / 2 + (cy - self.H / 2) * M.clamp((z - 1) / .12, 0, 1)
        return M.clamp(cx - W / S / 2, 0, self.W - W / S), M.clamp(cy - H / S / 2, 0, self.H - H / S), S


# ------------------------------------------------------------ орналастыру
_f = {}
def font(k, px):
    from PIL import ImageFont
    k = "acc" if k == "pin" else k
    if (k, px) not in _f: _f[k, px] = ImageFont.truetype(os.path.join(SKILL, "fonts", FONTS[k]), px)
    return _f[k, px]


def width(k, s, px): return font(k, px).getlength(s) + TRACK["acc" if k == "pin" else k] * px * (len(s) - 1)


def text_of(l):
    s = " ".join(w["w"] for w in l["words"]).strip("«»\"“”")
    return "«%s»" % s if l["k"] == "pin" else s


def place(L, maxw, cx, base=None, top=None, maxh=1e9, scale=1.0):
    """жолдар: px, x, base. base — соңғы үлкен жолдың табаны, top — блоктың төбесі (біреуі беріледі)"""
    out = []
    for l in L:
        k, s = l["k"], text_of(l); hi, lo = SIZE["acc" if k == "pin" else k]; px = int(hi * scale)
        while px > lo and width(k, s, px) > maxw: px -= 2
        out.append({"k": k, "s": s, "px": px, "w": width(k, s, px), "t": l["words"][0]["s"], "big": k in ("big", "acc", "pin")})
    y = 0
    for i, o in enumerate(out):
        bb = font(o["k"], o["px"]).getbbox(o["s"], anchor="ls"); o["asc"], o["desc"] = -bb[1], bb[3]
        if i:
            p = out[i - 1]                    # жолдар бір-біріне тығыз, түсті сөзге сәл кіреді
            gap = .8 if o["k"] in ("acc", "pin") else .96
            if not o["big"] and not p["big"]: gap = 1.12
            y += max(o["asc"] * gap, o["px"] * .5) + (p["px"] * .05 if not p["big"] else min(p["desc"], p["px"] * .12))
        o["y"] = y
    bigw = max(o["w"] for o in out)
    for o in out:                             # қысқа кіші сөз үлкен сөздің оң жағына ығысады
        sh = min(bigw * .2, (bigw - o["w"]) / 2) if not o["big"] and o["w"] < bigw * .5 else 0
        o["x"] = cx - o["w"] / 2 + sh
    h = out[-1]["y"] + out[-1]["desc"] + out[0]["asc"]
    if h > maxh and scale > .4: return place(L, maxw, cx, base, top, maxh, scale - .06)
    ref = next((o["y"] for o in out if o["big"]), 0)
    dy = base - ref if base is not None else top + out[0]["asc"]
    for o in out: o["y"] += dy
    return out


def resolve(video):
    import numpy as np
    name, wd = M.workdir(video)
    if not os.path.exists(os.path.join(wd, "syilyq.json")): M.die("алдымен prep және plan")
    info, P = M.jload(os.path.join(wd, "data.json")), M.jload(os.path.join(wd, "syilyq.json")); ws, dur, bad, iss = info["words"], info["dur"], [], []
    P["flashes"] = [tm(t, ws) for t in P.get("flashes", [])]
    for i, b in enumerate(P.setdefault("broll", [])):
        b["s"], b["e"] = tm(b["s"], ws), min(tm(b["e"], ws), dur)
        if not os.path.exists(b.get("file", "")): bad.append("кадр %d: файл жоқ: %s" % (i + 1, b.get("file")))
        if b["e"] - b["s"] < .8: bad.append("кадр %d: тым қысқа" % (i + 1))
        if i and b["s"] < P["broll"][i - 1]["e"] - .01: bad.append("кадр %d алдыңғысымен қабаттасады" % (i + 1))
    if bad: M.die("жоспарды түзет:\n- " + "\n- ".join(bad))
    geo = Geo(info, {})
    if P.get("camera", "auto") == "auto":
        c = [0] + sorted(t for t in P["flashes"] + [b["e"] for b in P["broll"]] if .5 < t < dur - .5) + [dur + 1]
        geo.segs = [(s, e, *((1.12, 1.0) if not i else (1.0, 1.0 + min(.07, .009 * (e - s))))) for i, (s, e) in enumerate(zip(c, c[1:]))]
    else: geo.segs = [(tm(x["s"], ws), tm(x["e"], ws), x["a"], x["b"]) for x in P["camera"]]
    pin, keep = None, []
    for i, p in enumerate(P["phrases"]):
        mid = (p["s"] + p["e"]) / 2; g = "фраза %d (%.1f с): " % (i + 1, p["s"])
        if any(b["s"] - .05 <= mid < b["e"] for b in P["broll"]): continue            # кадр үстінде сөз бір-бірлеп шығады
        for b in P["broll"]:
            if p["s"] < b["s"] < p["e"]: p["e"] = b["s"]
            elif p["s"] < b["e"] < p["e"]: p["s"] = b["e"]
        if pin and p["top"]: p["low"], p["top"] = p["top"] + p["low"], []             # жоғары орын бос емес
        hd = geo.head_span(p["s"], p["e"]); lay = []
        if p["top"]:
            ht = [x for x in (hair_top(video, geo, info, p["s"] + (p["e"] - p["s"]) * q) for q in (.25, .75)) if x is not None]
            hair = sum(ht) / len(ht) if ht else None; B = place(p["top"], 880, W / 2, base=0); b = next(o for o in B if o["big"])
            base = p.get("y") or (hair + b["px"] * p.get("over", .3 if len(b["s"].strip("«»")) > 4 else .02) if hair is not None else 620)
            room = base - M.SAFE_T; up = b["y"] - min(o["y"] - o["asc"] for o in B)
            if up > room:
                s = room / up
                if s < .5: iss.append(g + "бас тым жоғары, артында орын аз — мәтінде бұл бөлікті / белгісімен төменге түсір"); s = .5
                B = place(p["top"], 880, W / 2, base=base, scale=s)
            else: B = place(p["top"], 880, W / 2, base=base)
            for o in B: o["beh"] = hair is not None; o["end"] = p["e"]
            lay += B
            for o in B:
                if o["k"] == "pin": pin = p; o["end"] = dur + 1
            if pin is p:
                for o in B: o["end"] = dur + 1
        if p["low"]:
            y = p.get("y_low") or (max(hd[3] + .2 * (hd[3] - hd[1]), 980) if hd else 1100)
            y = min(y, M.SAFE_B - 200); fl = max(y, hd[3] + M.GAP if hd else 0)
            if hd and M.SAFE_B - (hd[3] + M.GAP) < 150: iss.append(g + "бет астында орын аз")
            B = place(p["low"], 2 * (M.LOW_R - W / 2) - 20, W / 2, top=fl, maxh=max(140, M.SAFE_B - fl))
            for o in B: o["beh"] = False; o["end"] = p["e"]
            lay += B
        for o in lay:
            if o["px"] <= SIZE["acc" if o["k"] == "pin" else o["k"]][1] and o["w"] > 760: iss.append(g + "«%s» тым ұзын" % o["s"])
            if p["e"] - o["t"] < .25 and o["end"] <= dur: iss.append(g + "«%s» көзге ілінбей кетеді (%.2f с)" % (o["s"], p["e"] - o["t"]))
        p["lay"], p["dir"] = lay, p.get("dir") or ("sol", "ong", "ast")[i % 3]; keep.append(p)
    P["phrases"] = keep
    # түсті сөз фонда көріне ме
    acc = np.float32(M.hex2rgb(P.get("accent") or ACCENT)); low = []
    for p in keep:
        for o in p["lay"]:
            if o["k"] not in ("acc", "pin"): continue
            t = min((p["s"] + p["e"]) / 2, dur - .1); src = M.grab(video, t, info)
            if src is None: continue
            r = geo.crop(src, t)[max(0, int(o["y"] - o["asc"])):int(o["y"]) + 1, max(0, int(o["x"])):int(o["x"] + o["w"])]
            if r.size and np.linalg.norm(np.median(r.reshape(-1, 3), 0)[::-1] - acc) < 50: low.append(o["s"])
    if low: iss.append("түсті сөз фонға сіңіп кетеді: %s — plan --keep --accent басқа түс" % ", ".join("«%s»" % s for s in low))
    print("МӘСЕЛЕЛЕР:\n- " + "\n- ".join(iss) if iss else "ТЕКСЕРУ: бәрі дұрыс")
    return P, (name, wd, info, geo)


def person(fr):
    import numpy as np, cv2
    if fr.shape[0] != H: fr = cv2.resize(fr, (W, H), interpolation=cv2.INTER_AREA)
    a = M.adam().mask(fr)
    return cv2.GaussianBlur(np.clip((a - .35) / .3, 0, 1), (0, 0), 1.2)


def hair_top(video, geo, info, t):
    import numpy as np
    t = min(t, info["dur"] - .1); src, h = M.grab(video, t, info), geo.head(t)
    if src is None or not h: return None
    a = person(geo.crop(src, t)); c = (h[0] + h[2]) / 2
    r = np.where((a[:max(1, int(h[3])), int(max(0, c - 50)):int(min(W, c + 50))] > .5).mean(1) > .5)[0]
    return float(r[0]) if len(r) else None


# ------------------------------------------------------------ сурет салу
class Comp:
    def __init__(self, P, info, geo):
        import numpy as np, cv2
        self.np, self.cv, self.P, self.info, self.geo, self.c, self.md, self.pa = np, cv2, P, info, geo, {}, {}, None
        self.acc = M.hex2rgb(P.get("accent") or ACCENT); h, l, s = colorsys.rgb_to_hls(*[v / 255 for v in self.acc])
        self.neon = tuple(int(255 * v) for v in colorsys.hls_to_rgb(h, max(.6, l), 1.0 if s > .1 else s))
        k = P.get("vinetka", .25); y = np.linspace(0, 1, H * K, dtype=np.float32); self.g = (1 - k * np.clip((y - .5) / .5, 0, 1) ** 1.3)[:, None, None]

    def sprite(self, k, s, px):
        """жолдың альфасы, шеті (PAD) жылжу бұлдырына орын қалдырады"""
        from PIL import Image, ImageDraw
        key = (k, s, px)
        if key not in self.c:
            p, f, tr = px * K, font(k, px * K), TRACK["acc" if k == "pin" else k] * px * K; A, B = int(p * 1.25), int(p * .5); pad = int(p * .4)
            m = Image.new("L", (int(width(k, s, p)) + 2 * pad, A + B), 0); d = ImageDraw.Draw(m)
            for i, ch in enumerate(s):        # әріптер бірінің үстіне бірі түскенде ақ болып қала береді
                x = f.getlength(s[:i + 1]) - f.getlength(ch) + tr * i; q = Image.new("L", m.size, 0) if k in ("acc", "pin") else None
                if q: ImageDraw.Draw(q).text((pad + x, A), ch, font=f, fill=255, anchor="ls"); m.paste(255, (0, 0), q)
                else: d.text((pad + x, A), ch, font=f, fill=255, anchor="ls")
            self.c[key] = (self.np.asarray(m, self.np.float32) / 255, pad, A)
        return self.c[key]

    def put(self, fr, a, x, y, col, k):
        np, (h, w) = self.np, a.shape; x0, y0, x1, y1 = max(0, x), max(0, y), min(fr.shape[1], x + w), min(fr.shape[0], y + h)
        if x1 <= x0 or y1 <= y0 or k <= 0: return
        s = a[y0 - y:y1 - y, x0 - x:x1 - x, None] * k; r = fr[y0:y1, x0:x1]
        fr[y0:y1, x0:x1] = (r * (1 - s) + np.float32(col[::-1]) * s + .5).astype(np.uint8)

    def line(self, fr, o, t, d):
        cv, np = self.cv, self.np; t0, end = o["t"] - .08, o["end"]
        if not t0 <= t < end: return
        p = M.clamp((t - t0) / IN, 0, 1); q = (1 - p) ** 3; v = 3 * (1 - p) ** 2 / IN; al = min(1, p * 2.6)
        D = {"sol": (-620, 0), "ong": (620, 0), "ast": (0, 210)}[d]; dx, dy, vx, vy = D[0] * q, D[1] * q, D[0] * v, D[1] * v
        if t > end - OUT and not o.get("fade"):                          # бүкіл блок оңға ұшып шығады
            z = (t - end + OUT) / OUT; dx += 900 * z ** 2.4; vx = 900 * 2.4 * z ** 1.4 / OUT; vy = 0; al = 1 - z ** 2
        a, pad, A = self.sprite(o["k"], o["s"], o["px"]); bx, by = [int(min(m, abs(u) / FPS * 1.15) * K) for m, u in ((420, vx), (150, vy))]
        ex, ey = bx // 2 + 1, by // 2 + 1
        if bx > 2 or by > 2: a = cv.blur(cv.copyMakeBorder(a, ey, ey, ex, ex, cv.BORDER_CONSTANT), (max(1, bx), max(1, by)), borderType=cv.BORDER_CONSTANT)
        else: ex = ey = 0
        x, y = round((o["x"] + dx) * K) - pad - ex, round((o["y"] + dy) * K) - A - ey; col = (255, 255, 255)
        if o["k"] in ("acc", "pin"): col = self.acc
        if o["k"] == "pin":                                              # шақыру сөзі неонша жанып, сосын басылады
            n = M.clamp(1 - (t - t0 - .55) / .7, 0, 1); col = tuple(int(c + (m - c) * n) for c, m in zip(self.acc, self.neon))
            if n > 0:
                e = int(.35 * o["px"] * K); key = ("glow", o["s"], o["px"])
                if key not in self.c: s = self.sprite(o["k"], o["s"], o["px"])[0]; self.c[key] = np.clip(cv.GaussianBlur(cv.copyMakeBorder(s, e, e, e, e, cv.BORDER_CONSTANT), (0, 0), e * .38) * 1.5, 0, 1)
                self.put(fr, self.c[key], round((o["x"] + dx) * K) - pad - e, round((o["y"] + dy) * K) - A - e, self.neon, .8 * n * al)
        if not (bx > 30 or by > 30):                                     # жұмсақ көлеңке — ала фонда оқылуы үшін
            key = ("sh", o["k"], o["s"], o["px"])
            if key not in self.c: self.c[key] = cv.GaussianBlur(self.sprite(o["k"], o["s"], o["px"])[0], (0, 0), max(4, o["px"] * .06) * K)
            self.put(fr, self.c[key], round((o["x"] + dx) * K) - pad, round((o["y"] + dy + 4) * K) - A, (0, 0, 0), .45 * al)
        self.put(fr, a, x, y, col, al)

    def frame(self, src, t):
        import nal
        np, cv = self.np, self.cv; el = next((b for b in self.P["broll"] if b["s"] <= t < b["e"]), None)
        if el:
            if el["s"] not in self.md: self.md = {el["s"]: nal.load_media(dict(el, kind="kadr"))}
            fr = np.zeros((H, W, 3), np.uint8); nal.KIND["kadr"](fr, dict(el, kind="kadr"), t - el["s"], el["e"] - el["s"], self.md[el["s"]])
            if K > 1: fr = cv.resize(fr, (W * K, H * K), interpolation=cv.INTER_CUBIC)
            fr = (fr * (.55 + .45 * abs(np.linspace(-1, 1, H * K, dtype=np.float32)) ** .7)[:, None, None]).astype(np.uint8) if el.get("dim", True) else fr
            L = [w for w in self.info["words"] if el["s"] - .15 <= w["s"] < el["e"]]
            w = next((w for w in reversed(L) if w["s"] - .05 <= t), None)
            if w and el.get("text", True):                               # бір сөзден, ортада
                s = M.disp(w["w"]); px = 100
                while px > 44 and width("ital", s, px) > 800: px -= 2
                self.line(fr, {"k": "ital", "s": s, "px": px, "x": W / 2 - width("ital", s, px) / 2, "y": H * .53, "t": -9, "end": 1e9}, t, "ast")
            self.pa = None
        else:
            clean = fr = self.geo.crop(src, t, K); act = [(o, p["dir"]) for p in self.P["phrases"] for o in p["lay"] if o["t"] - .08 <= t < o["end"]]
            act.sort(key=lambda x: (not x[0]["big"]))                    # кіші ақ сөз үлкеннің үстінде
            if any(o["beh"] for o, _ in act):
                a = person(clean)
                if self.pa is not None: a = .65 * a + .35 * self.pa
                self.pa = a; g = clean.copy()
                for o, d in act: o["beh"] and self.line(g, o, t, d)
                if K > 1: a = cv.resize(a, (W * K, H * K), interpolation=cv.INTER_LINEAR)
                fr = (g * (1 - a[:, :, None]) + clean * a[:, :, None]).astype(np.uint8)
            else: self.pa = None
            fr = (fr * self.g).astype(np.uint8)
            for o, d in act: o["beh"] or self.line(fr, o, t, d)
        for f in self.P["flashes"]:                                      # экспозиция жарқылы
            if 0 <= t - f < .45:
                n = (1 - (t - f) / .45) ** 1.8; x = fr.astype(np.float32); s = cv.resize(x, (W // 8, H // 8), interpolation=cv.INTER_AREA)
                b = cv.resize(cv.GaussianBlur(np.clip(s - 110, 0, 255), (0, 0), 6), (W * K, H * K)); fr = np.clip(x * (1 + 1.5 * n) + b * 1.1 * n, 0, 255).astype(np.uint8)
        return fr


def cmd_sketch(a):
    P, (name, wd, info, geo) = resolve(a.video); T = {f + .1: "жарқыл" for f in P["flashes"]}
    for p in P["phrases"]: T[max(p["s"], min(max(o["t"] for o in p["lay"]) + .3, p["e"] - OUT - .04))] = "мәтін"
    for b in P["broll"]: T[(b["s"] + b["e"]) / 2] = "кадр"
    ts = sorted(T); C, F = Comp(P, info, geo), []
    for t in ts:
        C.pa = None; fr = C.frame(M.grab(a.video, min(t, info["dur"] - .1), info), t)
        cy = (M.SAFE_T, M.SAFE_B); [fr.__setitem__((slice(y, y + 2), slice(None)), (0, 229, 255)) for y in cy]; F.append(fr)
    for i in range(0, len(F), 12): print("раскадровка: " + M.sheet(F[i:i + 12], ["%.1f с  %s" % (t, T[t]) for t in ts[i:i + 12]], os.path.join(M.DIRS["sketch"], "%s_раскадровка_%d.jpg" % (name, i // 12 + 1))))
    print("көк-сары сызықтар — қауіпсіз шек, дайын видеода болмайды")


# ------------------------------------------------------------ дыбыс және рендер
def auto_sfx(P):
    L, last = [], -9; add = lambda t, k, d: L.append({"t": round(max(0, t), 3), "sfx": k, "dB": d})
    for f in P["flashes"]: add(f, "uzyn_vush", -3); add(f, "bas", -2)
    for p in P["phrases"]:
        for o in p["lay"]:
            if o["k"] == "pin": add(o["t"], "sonar", -4)
            if o["t"] - last < 1.0 or any(abs(o["t"] - f) < .3 for f in P["flashes"]): continue
            add(o["t"], "vush", -6 if o["big"] else -9); last = o["t"]
            if o["big"] and o["px"] > 230: add(o["t"] + .05, "bas", -8)
    for b in P["broll"]: b["s"] > .3 and add(b["s"], "vush", -5)
    return L


def cmd_render(a):
    global K
    import numpy as np
    if a.k4: K = 2
    P, (name, wd, info, geo) = resolve(a.video); n = int(info["dur"] * FPS)
    if a.ulgi: n = min(n, int(a.sek * FPS))
    C = Comp(P, info, geo); s = min(max(geo.s0, min(1.0, geo.s0 * 1.1)) * K, max(1.0, geo.s0)); sw, sh = int(info["W"] * s) // 2 * 2, int(info["H"] * s) // 2 * 2
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", a.video, "-vf", (M.hdr_chain() + "," if info["hdr"] else "") + "scale=%d:%d,fps=%d,format=bgr24" % (sw, sh, FPS), "-f", "rawvideo", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    tmp = os.path.join(wd, "gv_video.mp4")
    enc = M.encoder(tmp, FPS, a.video if info["audio"] else None, (W * K, H * K), n / FPS, a.ulgi, 19)
    last = None
    for i in range(n):
        b = dec.stdout.read(sw * sh * 3)
        if len(b) == sw * sh * 3: last = np.frombuffer(b, np.uint8).reshape(sh, sw, 3)
        if last is None: M.die("видео оқылмады")
        enc.stdin.write(C.frame(last, i / FPS).tobytes())
        if i % (FPS * 5) == FPS * 5 - 1: print("  %d/%d сек" % (i // FPS + 1, n // FPS), flush=True)
    dec.terminate(); enc.stdin.close()
    if enc.wait(): M.die("жазу сәтсіз")
    out = os.path.join(wd, "ulgi.mp4") if a.ulgi else M.next_version(name)
    if info["audio"]:
        import muzyka
        sfx = [dict(x, t=tm(x["t"], info["words"])) for x in P.get("sfx") or []] + (auto_sfx(P) if P.get("auto_sfx", True) else [])
        mu = P.get("music"); x, rep = muzyka.mix(tmp, {"music": dict({"below": 12, "lift": 3}, **mu) if mu else None, "sfx": [q for q in sfx if q["t"] < n / FPS]})
        g = 10 ** ((P.get("lufs", -14) - muzyka.lufs(x)) / 20)
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", tmp, "-f", "f32le", "-ar", str(muzyka.SR), "-ac", "2", "-i", "-", "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-af", "alimiter=limit=0.94:level=0:attack=3:release=60",
                            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out], input=(x * g).astype(np.float32).tobytes(), stderr=subprocess.PIPE)
        if r.returncode: M.die(r.stderr.decode()[-300:])
        print("дыбыс:", rep, "→ %.1f LUFS" % muzyka.lufs(muzyka.read(out)))
    else: shutil.copy(tmp, out)
    mb = M.syidyr(out, a.max_mb)
    print("ДАЙЫН: %s  (%.1f с, %.1f МБ)" % (out, n / FPS, mb))


def setup():
    subprocess.run([sys.executable, M.__file__, "daiynda"], check=True)
    import sozder
    sozder.setup()


def main():
    if sys.argv[1:2] == ["setup"]: return setup()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); sp = p.add_subparsers(dest="c", required=True)
    q = sp.add_parser("prep"); q.add_argument("video"); q.add_argument("--text", required=True); q.add_argument("--lang", default="kk")
    q = sp.add_parser("plan"); q.add_argument("video"); q.add_argument("--keep", action="store_true"); q.add_argument("--accent")
    sp.add_parser("raskadrovka").add_argument("video")
    q = sp.add_parser("render"); q.add_argument("video"); q.add_argument("--ulgi", action="store_true"); q.add_argument("--k4", action="store_true"); q.add_argument("--sek", type=float, default=12); q.add_argument("--max-mb", type=float, default=90)
    a = p.parse_args(); {"prep": cmd_prep, "plan": cmd_plan, "raskadrovka": cmd_sketch, "render": cmd_render}[a.c](a)


if __name__ == "__main__": main()
