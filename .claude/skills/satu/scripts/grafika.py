"""Экран графикасы: субтитр, бастың артындағы сөз, ақ экрандар, белгілер, тақырып, уақыт жолағы.
Бәрі Python-да, тікелей кадрға салынады (браузер керек емес). Координаталар 1080x1920 бойынша, K=2 болса 4K."""
import math, os, re
import cv2, numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
import negiz as M
HERE = os.path.dirname(os.path.abspath(__file__)); SKILL = os.path.dirname(HERE)
W, H = M.W, M.H
FONTS = {"mont": M.FONT, "oswald": os.path.join(SKILL, "fonts", "Oswald.ttf"), "inter": os.path.join(SKILL, "fonts", "Inter.ttf")}
EMOJI = next((p for p in ("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf", os.path.join(M.CACHE, "NotoColorEmoji.ttf")) if os.path.exists(p)), None)

cl = lambda v, a=0.0, b=1.0: a if v < a else b if v > b else v
out3 = lambda x: 1 - (1 - cl(x)) ** 3
io = M.ease
spring = lambda x: 0.0 if x <= 0 else 1 - math.exp(-7 * x) * math.cos(11 * x)
fmt = lambda n: "{:,}".format(int(round(n))).replace(",", "\u00a0")


def tus(c):
    """"#RRGGBB" не "#RRGGBBAA" -> ((B, G, R), мөлдірлігі)"""
    if isinstance(c, (tuple, list)): return tuple(c), 1.0
    h = c.lstrip("#"); h = "".join(q * 2 for q in h) if len(h) in (3, 4) else h
    return (int(h[4:6], 16), int(h[2:4], 16), int(h[0:2], 16)), int(h[6:8], 16) / 255 if len(h) == 8 else 1.0


# ------------------------------------------------------------ құралдар
class Q:
    """K масштабындағы қалам. Спрайт: (түсі не None, альфа, x шеті, y шеті)"""
    def __init__(self, K=1): self.K, self.c, self.f = K, {}, {}

    def font(self, fam, wt, px):
        k = (fam, wt, px)
        if k not in self.f:
            f = ImageFont.truetype(FONTS.get(fam, fam), px)
            try:
                ax = f.get_variation_axes(); v = []
                for a in ax:
                    n = a["name"].decode() if isinstance(a["name"], bytes) else a["name"]
                    v.append(cl(wt if "eight" in n else px, a["minimum"], a["maximum"]))
                f.set_variation_by_axes(v)
            except OSError: pass
            self.f[k] = f
        return self.f[k]

    def w(self, s, fam, wt, px): return self.font(fam, wt, 200).getlength(s) * px / 200

    def fit(self, s, fam, wt, px, maxw):
        w = self.w(s, fam, wt, px); return px if w <= maxw else max(20, int(px * maxw / w))

    def memo(self, key, make):
        if key not in self.c:
            if len(self.c) > 900: self.c.clear()
            self.c[key] = make()
        return self.c[key]

    def text(self, s, fam, wt, px, stroke=0):
        """альфа маска; (x, y) — жолдың сол жағы мен табаны"""
        def make():
            p = max(1, round(px * self.K)); f = self.font(fam, wt, p); e = int(p * .45) + int(stroke * self.K); a = int(p * 1.15)
            m = Image.new("L", (int(f.getlength(s)) + 2 * e, a + int(p * .42) + 2 * e)); ImageDraw.Draw(m).text((e, e + a), s, font=f, fill=255, anchor="ls", stroke_width=int(stroke * self.K / 2))
            return np.asarray(m, np.float32) / 255, e, e + a
        return self.memo(("t", s, fam, wt, px, stroke), make)

    def rect(self, w, h, r):
        def make():
            a, b = max(1, round(w * self.K)), max(1, round(h * self.K)); m = Image.new("L", (a * 2, b * 2)); ImageDraw.Draw(m).rounded_rectangle([0, 0, a * 2 - 1, b * 2 - 1], min(r * self.K * 2, a, b), fill=255)
            return np.asarray(m.resize((a, b), Image.BOX), np.float32) / 255
        return self.memo(("r", round(w), round(h), r), make)

    def blur(self, key, a, s):
        """бұлдыр нұсқасы, деңгейі жуықталып сақталады"""
        s = round(s * self.K * 2) / 2
        if s < .5: return a, 0
        def make(): e = int(s * 2.2) + 1; return cv2.GaussianBlur(cv2.copyMakeBorder(a, e, e, e, e, cv2.BORDER_CONSTANT), (0, 0), s), e
        return self.memo(("b", key, s), make)

    def put(self, fr, a, x, y, col, k=1.0):
        """a — маска (не RGB суреті бар жұп), x, y — кадр пикселі"""
        if k <= .003: return
        rgb = None
        if isinstance(a, tuple): rgb, a = a
        else: col, q = tus(col); k *= q
        x, y = int(round(x)), int(round(y)); h, w = a.shape; x0, y0, x1, y1 = max(0, x), max(0, y), min(fr.shape[1], x + w), min(fr.shape[0], y + h)
        if x1 <= x0 or y1 <= y0: return
        s = (slice(y0 - y, y1 - y), slice(x0 - x, x1 - x)); m = a[s][:, :, None] * k; r = fr[y0:y1, x0:x1]
        r[:] = (r * (1 - m) + (np.float32(col) * m if rgb is None else rgb[s] * k) + .5).clip(0, 255).astype(np.uint8)

    def write(self, fr, s, fam, wt, px, x, base, col, k=1.0, z=1.0, bl=0.0, sh=None, stroke=None):
        """мәтін; z — өз ортасынан үлкейту, bl — бұлдыр, sh=(жылжу, бұлдыр, қоюлық) көлеңке, stroke=(px, түс)"""
        if k <= .003 or not s: return
        def lay(st, blur, dy, col, k):
            a, ex, ey = self.text(s, fam, wt, px, st); key = ("t", s, fam, wt, px, st); X, Y = x * self.K - ex, (base + dy) * self.K - ey
            if abs(z - 1) > .004:
                q = round(z, 2); a0 = a; a = self.memo(("z", key, q), lambda: cv2.resize(a0, None, fx=q, fy=q, interpolation=cv2.INTER_AREA if q < 1 else cv2.INTER_LINEAR)); key = ("z", key, q)
                cx, cy = X + a0.shape[1] / 2, (base - px * .35 + dy) * self.K; X, Y = cx - a.shape[1] / 2, cy - (ey - px * .35 * self.K) * q
            a, e = self.blur(key, a, blur); self.put(fr, a, X - e, Y - e, col, k)
        if sh and bl < 6: lay(stroke[0] if stroke else 0, sh[1] + bl, sh[0], (0, 0, 0), sh[2] * k)
        if stroke: lay(stroke[0], bl, 0, stroke[1], k)
        lay(0, bl, 0, col, k)

    def image(self, path, w, h):
        """суретті w×h жәшікке сыйдыру: (premult BGR, альфа)"""
        def make():
            im = ImageOps.exif_transpose(Image.open(path)).convert("RGBA"); q = min(w * self.K / im.width, h * self.K / im.height); im = im.resize((max(1, int(im.width * q)), max(1, int(im.height * q))), Image.LANCZOS)
            a = np.asarray(im, np.float32); al = a[:, :, 3] / 255; return a[:, :, 2::-1] * al[:, :, None], al
        return self.memo(("i", path, w, h), make)

    def icon(self, n, s, col="#111111"):
        """icons/ ішіндегі ат, өз файлы не эмодзи"""
        p = os.path.join(SKILL, "icons", "%s.png" % n)
        if n and os.path.exists(p):
            rgb, al = self.image(p, s, s); c, _ = tus(col); return self.memo(("ic", n, s, col), lambda: (np.float32(c) * al[:, :, None], al))
        if n and os.path.exists(n): return self.image(n, s, s)
        def make():
            if not EMOJI: M.die("эмодзи қарпі жоқ: negiz.py daiynda")
            im = Image.new("RGBA", (300, 170)); ImageDraw.Draw(im).text((20, 15), n, font=ImageFont.truetype(EMOJI, 109), embedded_color=True); b = im.getbbox()
            if not b: M.die("белгіше табылмады: %r" % n)
            im = im.crop(b); q = s * .92 * self.K / max(im.size); im = im.resize((max(1, int(im.width * q)), max(1, int(im.height * q))), Image.LANCZOS)
            a = np.asarray(im, np.float32); al = a[:, :, 3] / 255; return a[:, :, 2::-1] * al[:, :, None], al
        return self.memo(("e", n, s), make)

    def pic(self, fr, im, cx, cy, k=1.0, z=1.0, bl=0.0, sh=0.0):
        """сурет не белгіше, ортасы (cx, cy)"""
        rgb, al = im
        if z < .02 or k <= .003: return
        if abs(z - 1) > .004: rgb, al = [cv2.resize(q, None, fx=z, fy=z, interpolation=cv2.INTER_AREA if z < 1 else cv2.INTER_LINEAR) for q in (rgb, al)]
        x, y = cx * self.K - al.shape[1] / 2, cy * self.K - al.shape[0] / 2
        if sh: e = int(40 * self.K); s = cv2.GaussianBlur(cv2.copyMakeBorder(al, e, e, e, e, cv2.BORDER_CONSTANT), (0, 0), 14 * self.K); self.put(fr, s, x - e, y - e + 20 * self.K, (0, 0, 0), sh * k)
        if bl > 1: s = bl * self.K; rgb, al = cv2.GaussianBlur(rgb, (0, 0), s), cv2.GaussianBlur(al, (0, 0), s)
        self.put(fr, (rgb, al), x, y, None, k)

    def box(self, fr, x, y, w, h, r, col, k=1.0, sh=0.0):
        if w < 1 or h < 1: return
        a = self.rect(w, h, r)
        if sh:
            e = int(60 * self.K); b = self.memo(("bs", round(w), round(h), r), lambda: cv2.GaussianBlur(cv2.copyMakeBorder(a, e, e, e, e, cv2.BORDER_CONSTANT), (0, 0), 20 * self.K)); self.put(fr, b, x * self.K - e, (y + 14) * self.K - e, (40, 24, 24), sh * k)
        self.put(fr, a, x * self.K, y * self.K, col, k)


# ------------------------------------------------------------ сахна
class Sahna:
    def __init__(self, P, K=1):
        self.P, self.K, self.q = P, K, Q(K); m = P.get("font") == "mont"
        self.big, self.bw, self.th, self.tw = ("mont", 900, "mont", 500) if m else ("oswald", 700, "inter", 400)
        self.mont, self.acc = m, P["accent"]
        for c in P["chunks"]: (self.lay_qatar if "words" in c else self.lay_blok)(c)
        for e in P["screens"]: e["_k"] = getattr(self, "e_" + e["kind"])(e)

    # -------- субтитр: жіңішке / ҮЛКЕН / жіңішке баспалдақ
    def lay_blok(self, c):
        q, L, y = self.q, [], 0
        for l in c["lines"]:
            big = l["k"] != "thin"; fam, wt = (self.big, self.bw) if big else (self.th, self.tw); ws = [w["w"].upper() if big else w["w"] for w in l["words"]]
            px = q.fit(" ".join(ws), fam, wt, self.P["keypx"] if big else 54, c["maxw"]); h = px * 1.08 + 6 if big else 62; xs = [q.w(" ".join(ws[:i]) + (" " if i else ""), fam, wt, px) for i in range(len(ws))]
            L.append({"big": big, "white": l["k"] == "white", "fam": fam, "wt": wt, "px": px, "w": q.w(" ".join(ws), fam, wt, px), "y": y + (px * .92 if big else 46), "ws": [(s, x, l["words"][0]["s"] if big else w["s"]) for s, x, w in zip(ws, xs, l["words"])]}); y += h
        m = max(l["w"] + i * 34 for i, l in enumerate(L)); m = min(m, c["maxw"])
        for i, l in enumerate(L):
            o = (m - l["w"]) / 2 if c["al"] == "orta" else m - l["w"] - (len(L) - 1 - i) * 34 if c["al"] == "ong" else i * 34; l["x"] = cl(o, 0, max(0, c["maxw"] - l["w"]))
        wd = max(l["x"] + l["w"] for l in L); c["_x"] = c["x0"] + (c["x1"] - c["x0"] - wd) / 2 if c["al"] == "orta" else c["x1"] - wd if c["al"] == "ong" else c["x0"]; c["_L"] = L

    def blok(self, fr, c, t):
        o = io((c["e"] - t) / .14); dark = c.get("dark")
        for l in c["_L"]:
            for s, x, ts in l["ws"]:
                p = out3((t - ts + .06) / (.3 if l["big"] else .22))
                col = ("#111111" if l["big"] else "#333333") if dark else "#ffffff" if l["white"] or not l["big"] else self.acc
                self.q.write(fr, s, l["fam"], l["wt"], l["px"], c["_x"] + l["x"] + x, c["y"] + l["y"], col, min(1, p * 1.5) * o, bl=(1 - p) * (16 if l["big"] else 8) + (1 - o) * 9, sh=None if dark else (4, 9, .5) if l["big"] else (2, 5, .6))

    # -------- субтитр: қатар (айтылып жатқан сөз бөлектеледі) не бір сөз
    def lay_qatar(self, c):
        S, q = self.P["sub"], self.q; fam, wt, px = S.get("qarip", "mont"), S.get("qalyn", 800), S.get("px", 76); mx = c["x1"] - c["x0"] - (60 if S.get("fon") else 0)
        ws = [w["w"].upper() if S.get("bas") else w["w"].lower() if S.get("kishi") else w["w"] for w in c["words"]]; one = S["tur"] == "bir"
        while True:
            sp = px * .27; wd = [q.w(s, fam, wt, px) for s in ws]; rows, r, x = [], [], 0
            for i, w in enumerate(wd):
                if r and x + sp + w > mx: rows.append(r); r, x = [], 0
                r.append(i); x += w + (sp if len(r) > 1 else 0)
            rows.append(r)
            if (len(rows) <= (1 if one else S.get("jol", 2)) and max(wd) <= mx) or px <= 30: break
            px -= 2
        if len(rows) == 2 and len(rows[1]) == 1 and len(rows[0]) > 2: rows = [rows[0][:-1], rows[0][-1:] + rows[1]] if sum(wd[i] for i in rows[0][-1:] + rows[1]) + sp <= mx else rows
        lh = px * S.get("lh", 1.24); hh = lh * len(rows); G = []
        for j, r in enumerate(rows):
            rw = sum(wd[i] for i in r) + sp * (len(r) - 1); x = c["x0"] if S.get("al") == "sol" else (c["x0"] + c["x1"]) / 2 - rw / 2; b = c["y"] - hh / 2 + lh * j + lh / 2 + px * .35
            if S.get("al") == "sol" and S.get("fon"): x += 30
            for i in r: G.append((ws[i], c["words"][i], x, b, wd[i])); x += wd[i] + sp
            rows[j] = (rw, b)
        c["_g"], c["_px"], c["_rows"], c["_lh"] = G, px, rows, lh

    def qatar(self, fr, c, t):
        S, q, px = self.P["sub"], self.q, c["_px"]; fam, wt = S.get("qarip", "mont"), S.get("qalyn", 800); u = t - c["s"] + .04; k = S.get("kiru", "pop")
        z = .82 + .18 * spring(u * 1.6) if k == "pop" and u < .5 else 1; dy = (1 - out3(u / .22)) * 46 if k == "jogary" else 0; al = 1 if k == "joq" else cl(u / .07); bl = (1 - out3(u / .25)) * 12 if k == "blur" else 0
        cx = c["x0"] if S.get("al") == "sol" else (c["x0"] + c["x1"]) / 2; T = lambda x, y: (cx + (x - cx) * z, c["y"] + dy + (y - c["y"]) * z); r = S.get("radius", 18)
        if S.get("fon"):
            if S.get("fon_tur") == "jol":                # әр жолға бөлек жапсырма
                for w, b in c["_rows"]:
                    x = c["x0"] + 30 if S.get("al") == "sol" else (c["x0"] + c["x1"]) / 2 - w / 2; X, Y = T(x - 26, b - px * .35 - c["_lh"] * .5); q.box(fr, X, Y, (w + 52) * z, (c["_lh"] + 1) * z, r, S["fon"], al)
            else:
                w = max(w for w, _ in c["_rows"]); x = c["x0"] + 30 if S.get("al") == "sol" else (c["x0"] + c["x1"]) / 2 - w / 2; h = c["_lh"] * len(c["_rows"]); X, Y = T(x - 30, c["y"] - h / 2 - 14); q.box(fr, X, Y, (w + 60) * z, (h + 28) * z, r, S["fon"], al)
        on = max([i for i, g in enumerate(c["_g"]) if t >= g[1]["s"] - .04], default=-1); ac = S.get("ekpin") or self.acc
        for i, (s, w, x, b, wd) in enumerate(c["_g"]):
            if S.get("birtindep") and t < w["s"] - .04: continue
            act = i == on and S["tur"] != "bir" and S.get("belgileu", True); X, Y = T(x, b)
            if act and S.get("ekpin_fon"): q.box(fr, X - 12 * z, Y - px * (.35 + .56) * z, (wd + 24) * z, px * 1.12 * z, int(r * .7), S["ekpin_fon"], al)
            col = S.get("ekpin_tus", "#ffffff") if act and S.get("ekpin_fon") else ac if act or w["k"] != "thin" else S.get("tus", "#ffffff"); zz = z * (1 + S.get("belgi_zoom", 0) * out3((t - w["s"] + .04) / .12) if act else 1)
            q.write(fr, s, fam, wt, px, X - wd * (1 - z) / 2, Y - px * .35 * (z - 1) if z != 1 else Y, col, al, zz, bl, None if S.get("kolenke") is False or S.get("fon") else (3, 8, .6), (S.get("jiek_px", 14), S["jiek"]) if S.get("jiek") else None)

    # -------- бастың артындағы алып сөз
    def behind(self, fr, t):
        any_ = False
        for b in self.P["behind"]:
            if not b["s"] - .08 <= t < b["e"]: continue
            any_ = True; q = self.q; s = b["text"].upper(); px = q.fit(s, self.big, self.bw, b.get("px", 300 if self.mont else 400), 1000); base = max(150 + px * .95, b["head"] + px * (b.get("over", .42) - .12))
            p, o = out3((t - b["s"] + .08) / .36), io((b["e"] - t) / .2); bl = (1 - p) * 26 + (1 - o) * 18; z = 1.18 - .18 * p + .012 * (t - b["s"]); k = min(cl((t - b["s"] + .08) / .12), o)
            q.write(fr, s, self.big, self.bw, px, W / 2 - q.w(s, self.big, self.bw, px) / 2, base, b.get("color") or self.acc, k, z, bl, (8, 16, .4))
            if b.get("top"):
                s = b["top"].upper(); px2 = q.fit(s, self.big, self.bw, 130, 800); q.write(fr, s, self.big, self.bw, px2, W / 2 - q.w(s, self.big, self.bw, px2) / 2, base - px * .98, "#ffffff", k, z, bl, (6, 12, .4))
        return any_

    # -------- кадр үстіндегі белгілер
    def badge(self, fr, b, t):
        q, u = self.q, t - b["s"]; o = io((b["e"] - t) / .16); z = max(.02, spring(u * 1.15)); k = min(cl(u / .08), o); y = b["y"] + 3 * math.sin(u * 2)
        cn = self.P["fps"]
        if b["kind"] == "emodzi": s = b.get("size", 150); q.pic(fr, q.icon(b["icon"], s, "#ffffff"), b["x"] + s / 2, y + s / 2, k, z, sh=.4); return
        w = 200 if b["kind"] == "chip" else 260; h = 200 if b["kind"] == "chip" else 210; cx, cy = b["x"] + w / 2, y + h / 2; X, Y = cx - w / 2 * z, cy - h / 2 * z
        if b["kind"] == "chip":
            for i in range(13):
                p = (22 + i * 12.6) * z
                for a, c, d, e in ((X + p, Y, 6, 16), (X + p, Y + (h - 16) * z, 6, 16), (X, Y + p, 16, 6), (X + (w - 16) * z, Y + p, 16, 6)): q.box(fr, a, c, d * z, e * z, 1, "#d9d9d9", k)
            q.box(fr, X + 13 * z, Y + 13 * z, 174 * z, 174 * z, 18, "#17181b", k, .5); px = q.fit(b["text"], self.big, self.bw, 82, 150) * z; q.write(fr, b["text"], self.big, self.bw, max(8, int(px)), cx - q.w(b["text"], self.big, self.bw, int(px)) / 2, cy + px * .37, self.acc, k)
            if b.get("small"): q.write(fr, b["small"], self.th, self.tw, 42, cx - q.w(b["small"], self.th, self.tw, 42) / 2, b["y"] + h + 48, "#ffffff", k, sh=(2, 6, .7))
        else:
            q.box(fr, X, Y, w * z, h * z, 34, "#efefefec", k, .35); s = str(b.get("text", ""))
            if b.get("to") is not None: s = fmt(b.get("from", 0) + (b["to"] - b.get("from", 0)) * out3(u / b.get("cnt", .8)))
            px = max(8, int(q.fit(fmt(max(b["to"], b.get("from", 0))) if b.get("to") is not None else s, self.big, self.bw, 108, w - 40) * z)); q.write(fr, s, self.big, self.bw, px, cx - q.w(s, self.big, self.bw, px) / 2, cy + (8 if b.get("small") else px * .36), "#111111", k)
            if b.get("small"): p2 = max(8, int(44 * z)); q.write(fr, b["small"], self.th, self.tw, p2, cx - q.w(b["small"], self.th, self.tw, p2) / 2, cy + 68 * z, "#444444", k)

    # -------- ақ экрандар. e_* бір рет орналастырады да, салатын функция қайтарады
    def bas(self, s, y=300):
        """жіңішке тақырып + ҚАЛЫҢ (*белгіленгені* маркермен) + астындағы жол -> (функция, төменгі шегі)"""
        q, D = self.q, []
        if s.get("thin"): px = q.fit(s["thin"], self.th, self.tw, 56, 900); D.append(("t", s["thin"], px, y + 50, .1)); y += 76
        if s.get("title"):
            P = [(x, i % 2) for i, x in enumerate(s["title"].upper().split("*")) if x]; full = "".join(x for x, _ in P); px = q.fit(full, self.big, self.bw, int(s.get("tpx") or self.P["keypx"] * 1.22), 900); x = W / 2 - q.w(full, self.big, self.bw, px) / 2; y += px * 1.12; seg = []
            for p, m in P: w = q.w(p, self.big, self.bw, px); seg.append((p, m, x, w)); x += w
            D.append(("b", seg, px, y - px * .16, .25)); y += 8
        if s.get("after"): px = q.fit(s["after"], self.th, self.tw, 56, 900); D.append(("t", s["after"], px, y + 74, .45)); y += 100

        def draw(fr, u):
            n = 0
            for k, v, px, b, st in D:
                p = out3((u - st) / .35); a, bl = min(1, p * 1.5), (1 - p) * 14
                if k == "t": q.write(fr, v, self.th, self.tw, px, W / 2 - q.w(v, self.th, self.tw, px) / 2, b, "#444444", a, bl=bl); continue
                for x, m, X, w in v:
                    if m: q.box(fr, X - px * .06, b - px * .36, (w + px * .12) * io((u - .75 - n * .15) / .35), px * .44, 0, self.acc, 1); n += 1
                for x, m, X, w in v: q.write(fr, x, self.big, self.bw, px, X, b, "#111111", a, bl=bl)
        return draw, y

    def glow(self, fr, c, k, y=1000):
        if k <= .01: return
        def make(): yy, xx = np.mgrid[0:H // 8, 0:W // 8].astype(np.float32) * 8; return cv2.resize(np.clip(1 - np.hypot((xx - 540) / 600, (yy - y) / 800), 0, 1), (W * self.K, H * self.K))
        self.q.put(fr, self.q.memo(("gl", y), make), 0, 0, c, k)

    def tick(self, fr, x, y, d, z, n=None):
        """сары дөңгелек ішінде құсбелгі не нөмір; (x, y) — ортасы"""
        if z < .05: return
        r = d * z / 2; self.q.box(fr, x - r, y - r, 2 * r, 2 * r, int(r) + 1, self.acc, 1)
        if n: px = max(6, int(d * .56 * z)); self.q.write(fr, n, self.big, self.bw, px, x - self.q.w(n, self.big, self.bw, px) / 2, y + px * .37, "#111111"); return
        p = [(int((x + a * r) * self.K), int((y + b * r) * self.K)) for a, b in ((-.42, .04), (-.1, .36), (.46, -.3))]; cv2.polylines(fr, [np.int32(p)], False, (17, 17, 17), max(1, int(r * .2 * self.K)), cv2.LINE_AA)

    def e_tekst(self, s): h, _ = self.bas(s, s.get("y", 600)); return lambda fr, u, t: h(fr, u)

    def e_kartochka(self, s):
        q = self.q; h, y = self.bas(s); y0 = y + 50; n = len(s["items"])

        def f(fr, u, t):
            self.glow(fr, self.acc, .25 * io(u / .8)); h(fr, u)
            for i, it in enumerate(s["items"]):
                a = t - s["times"][i]; k, o = cl(a / .15), out3(a / .4); x = 335 if n % 2 and i == n - 1 else 115 + i % 2 * 440; Y = y0 + i // 2 * 440 + (1 - o) * 70
                if k <= 0: continue
                q.box(fr, x, Y, 410, 410, 40, "#ffffff", k, .16); q.pic(fr, q.icon(it.get("icon", ""), 130), x + 205, Y + 110, k); yy = Y + 250
                if it.get("small"): px = q.fit(it["small"], self.th, self.tw, 46, 360); q.write(fr, it["small"], self.th, self.tw, px, x + 205 - q.w(it["small"], self.th, self.tw, px) / 2, yy, "#444444", k); yy += 98
                else: yy += 60
                T = it["text"].upper(); px = q.fit(T, self.big, self.bw, 92, 350); q.write(fr, T, self.big, self.bw, px, x + 205 - q.w(T, self.big, self.bw, px) / 2, yy, "#111111", k); self.tick(fr, x + 410 - 54, Y + 54, 64, spring(a - .25))
        return f

    def e_galereya(self, s):
        q = self.q; h, y = self.bas(s); y0, BH, n = y + 60, 620, len(s["items"]); tw = min(210, 860 / max(1, n - 1))

        def f(fr, u, t):
            for i, it in enumerate(s["items"]):
                a = t - s["times"][i]; z = t - s["times"][i + 1] if i < n - 1 else -1; self.glow(fr, it.get("color", "#999999"), .32 * min(io(a / .5), 1 - io(z / .5)), 920)
            h(fr, u)
            for i, it in enumerate(s["items"]):
                a = t - s["times"][i]; z = t - s["times"][i + 1] if i < n - 1 else -1
                if a <= 0: continue
                k = io((z + .05) / .4); sc = (.85 + .15 * out3(a / .4)) * (1 - k) + .27 * k; x = 540 + (110 + tw * (i + .5) - 540) * k; Y = y0 + BH / 2 + (BH / 2 + 230) * k; q.pic(fr, q.image(it["src"], 800, BH), x, Y, cl(a / .2), sc, sh=.25)
                o = min(cl(a / .2), 1 - cl((z + .1) / .15)); T = it.get("text", ""); w = q.w(T, self.th, self.tw, 60)
                if T: q.box(fr, 540 - w / 2 - 64, y0 + BH + 48, 42, 42, 21, it.get("color", "#999999"), o); q.write(fr, T, self.th, self.tw, 60, 540 - w / 2, y0 + BH + 90, "#222222", o)
        return f

    def wrap(self, s, px, mx):
        r = [""]
        for w in s.split(): r = r[:-1] + [(r[-1] + " " + w).strip()] if self.q.w((r[-1] + " " + w).strip(), self.th, self.tw, px) <= mx or not r[-1] else r + [w]
        return r

    def e_komplekt(self, s):
        q = self.q; h, y = self.bas(s); y0, n = y + 60, len(s["items"]); ih = min(185, 820 / n - 28); X, w, px = (540, 440, 42) if s.get("src") else (190, 700, 54); T = [self.wrap(i["text"], px, w - (145 if s.get("src") else 170)) for i in s["items"]]

        def f(fr, u, t):
            h(fr, u); p = out3((u - .1) / .4)
            if s.get("src"): q.pic(fr, q.image(s["src"], 440, 860), 290, y0 + 430 + (1 - p) * 40, min(1, p * 1.5), 1, (1 - p) * 16, .3)
            for i, it in enumerate(s["items"]):
                a = t - s["times"][i]; k = cl(a / .15); x = X + (1 - out3(a / .4)) * 90; Y = y0 + 20 + i * (ih + 28)
                if k <= 0: continue
                q.box(fr, x, Y, w, ih, 32, "#ffffff", k, .16); q.pic(fr, q.icon(it.get("icon", ""), 72), x + 70, Y + ih / 2, k)
                for j, r in enumerate(T[i][:3]): q.write(fr, r, self.th, self.tw, px, x + 130, Y + ih / 2 + px * .36 + (j - (len(T[i][:3]) - 1) / 2) * px * 1.12, "#111111", k)
                self.tick(fr, x + w - 14, Y + 10, 56, spring(a - .15), str(i + 1))
        return f

    def e_salystyru(self, s):
        q = self.q; h, y = self.bas(s); y0 = y + 70; mx = max(i["to"] for i in s["items"])

        def f(fr, u, t):
            h(fr, u)
            for i, it in enumerate(s["items"]):
                a = t - s["times"][i]; p = out3(a / .3); k, bl = min(1, p * 1.5), (1 - p) * 12; v = out3((a - .1) / 1.1); Y = y0 + i * 390; x = 110
                q.write(fr, it["text"], self.th, self.tw, 58, x, Y + 52, "#333333", k, bl=bl)
                if it.get("pre"): q.write(fr, it["pre"], self.th, self.tw, 56, x, Y + 250, "#444444", k, bl=bl); x += q.w(it["pre"], self.th, self.tw, 56) + 20
                n = fmt(it["to"] * v); q.write(fr, n, self.big, self.bw, 190, x, Y + 250, "#111111", k, bl=bl); x += q.w(n, self.big, self.bw, 190) + 20
                if it.get("unit"): q.write(fr, it["unit"], self.th, self.tw, 56, x, Y + 250, "#444444", k, bl=bl)
                q.box(fr, 110, Y + 288, 820, 20, 10, "#e2e2e6", k); q.box(fr, 110, Y + 288, max(20, 820 * v * it["to"] / mx), 20, 10, self.acc if it["to"] == mx else "#b9b9bd", k * cl(v * 20))
        return f

    def e_syilyq(self, s):
        q = self.q; h, y = self.bas(s, 330); Y0 = y + 90; t0, t1 = s["times"]; free = s.get("free", "СЫЙЛЫҚҚА").upper(); pf = q.fit(free, self.big, self.bw, 140, 680); wf = q.w(free, self.big, self.bw, pf)

        def f(fr, u, t):
            h(fr, u); a = t - t0; k = cl(a / .2); Y = Y0 + (1 - out3(a / .4)) * 50
            if k <= 0: return
            q.box(fr, 140, Y, 800, 800, 40, "#ffffff", k, .16)
            q.pic(fr, q.image(s["src"], 520, 270) if s.get("src") else q.icon(s.get("icon", "gift"), 180), 540, Y + 180, k)
            T = s.get("text", ""); px = q.fit(T, self.th, self.tw, 56, 720); q.write(fr, T, self.th, self.tw, px, 540 - q.w(T, self.th, self.tw, px) / 2, Y + 395, "#444444", k)
            n = fmt(s["price"] * out3((a - .1) / .9)) + (" " + s["unit"] if s.get("unit") else ""); w = q.w(n, self.big, self.bw, 140); e = t - t1; q.write(fr, n, self.big, self.bw, 140, 540 - w / 2, Y + 555, "#111111", k * (1 - .45 * io(e / .3)))
            q.box(fr, 540 - w * .54, Y + 500, w * 1.08 * io(e / .25), 14, 7, "#111111", k); p = out3((e - .12) / .35)
            q.box(fr, 540 - wf / 2 - 8, Y + 725 - pf * .36, (wf + 16) * io((e - .4) / .3), pf * .44, 0, self.acc, 1); q.write(fr, free, self.big, self.bw, pf, 540 - wf / 2, Y + 725, "#111111", min(1, p * 1.5) if e > .12 else 0, bl=(1 - p) * 18)
        return f

    def e_jol(self, s):
        q = self.q; h, y = self.bas(dict(s, tpx=s.get("tpx") or self.P["keypx"] * 2), 420); Y = y + 200; T0 = s["times"][0]; D = max(.8, min(1.8, s["e"] - T0 - .6))
        v = np.linspace(0, 1, 90); C = [np.outer((1 - v) ** 3, a) + np.outer(3 * v * (1 - v) ** 2, b) + np.outer(3 * v * v * (1 - v), c) + np.outer(v ** 3, d) for a, b, c, d in [((190, 60), (350, -90), (610, 190), (890, 40))]][0] + (0, Y)

        def f(fr, u, t):
            h(fr, u); a = t - T0; k = io((a - .2) / D); m = max(2, int(90 * k)); P = np.int32(C[:m] * self.K * 16)
            if a > 0:
                cv2.polylines(fr, [P], False, tus(self.acc)[0], int(13 * self.K), cv2.LINE_AA, 4); x, yy = C[m - 1]; q.box(fr, x - 15, yy - 15, 30, 30, 15, "#111111")
            q.pic(fr, q.icon(s.get("a", "store"), 110), 185, Y - 25, 1, spring(a)); q.pic(fr, q.icon(s.get("b", "house"), 110), 895, Y - 45, 1, spring(a - .1 - D * .85))
        return f

    def screen(self, fr, t):
        """толық экран; өтпелерімен"""
        s = next((x for x in self.P["screens"] if x["s"] <= t < x["e"]), None)
        if not s: return fr, None
        u, z = t - s["s"], s["e"] - t; c = np.empty_like(fr); c[:] = tus(self.P.get("ekran_fon", "#f5f5f8"))[0]; s["_k"](c, u, t); fh, fw = fr.shape[:2]
        if s["trans"] == "baspaldaq" and u < .45:
            for i in range(8): b = int(fh * (1 - io((u - .026 * i) / .22))); a, e = fw * i // 8, fw * (i + 1) // 8; c[:b, a:e] = fr[:b, a:e]
        if s["out"] == "jogary" and z < .32: d = int(fh * (1 - cl(z / .32)) ** 2.2); c = np.concatenate([c[d:], fr[fh - d:]]) if d else c
        if s["out"] == "sonu" and z < .25: c = cv2.addWeighted(c, io(z / .25), fr, 1 - io(z / .25), 0)
        return c, s

    # -------- ең үстіңгі қабат
    def front(self, fr, t):
        q, P = self.q, self.P
        for b in P["trackers"]:
            if b["s"] <= t < b["e"]:
                r = b["boxes"][int(cl(round((t - b["s"]) * P["fps"]), 0, len(b["boxes"]) - 1))]
                if r:
                    x, y, w, h = [int(v * self.K) for v in r]; L = int(min(w, h) * .26); th = int(14 * self.K)
                    for a, c, dx, dy in ((x, y, 1, 1), (x + w, y, -1, 1), (x, y + h, 1, -1), (x + w, y + h, -1, -1)): cv2.line(fr, (a, c), (a + dx * L, c), (106, 240, 34), th, cv2.LINE_AA); cv2.line(fr, (a, c), (a, c + dy * L), (106, 240, 34), th, cv2.LINE_AA)
        for b in P["badges"]:
            if b["s"] <= t < b["e"]: self.badge(fr, b, t)
        for c in [c for c in P["chunks"] if c["s"] - .06 <= t < c["e"]][-1:]:
            (self.qatar if "words" in c else self.blok)(fr, c, t)
        h = P.get("titul")
        if h and h.get("s", 0) <= t < h.get("e", 1e9):
            fam, wt, px = h.get("qarip", "mont"), h.get("qalyn", 800), h.get("px", 54); k = cl((t - h["s"]) / .15) if h.get("s") else 1; y = h.get("y", 250)
            for l in h["text"].split("|"):
                S = [(x, i % 2) for i, x in enumerate(l.split("*")) if x]; full = "".join(x for x, _ in S); p = q.fit(full, fam, wt, px, 880); w = q.w(full, fam, wt, p); x = W / 2 - w / 2
                if h.get("fon"): q.box(fr, x - 30, y, w + 60, p * 1.5, h.get("radius", 22), h["fon"], k)
                for s, m in S: q.write(fr, s, fam, wt, p, x, y + p * 1.1, h.get("ekpin", self.acc) if m else h.get("tus", "#111111" if h.get("fon") else "#ffffff"), k, sh=None if h.get("fon") else (3, 8, .6)); x += q.w(s, fam, wt, p)
                y += p * (1.5 if h.get("fon") else 1.2)
        j = P.get("jolaq")
        if j: q.box(fr, 0, j.get("y", 0), W, j.get("h", 10), 0, j.get("fon", "#ffffff40")); q.box(fr, 0, j.get("y", 0), max(1, W * cl(t / P["dur"])), j.get("h", 10), 0, j.get("tus", self.acc))
        for f in P["flashes"]:
            if f["t"] - .1 <= t < f["t"] + .3:
                k = (io((t - f["t"] + .1) / .1) if t < f["t"] else 1 - io((t - f["t"]) / .3)) * f.get("k", .9); fr[:] = cv2.addWeighted(fr, 1 - k, np.full_like(fr, tus(f.get("color", "#fff6e4"))[0]), k, 0)
        return fr
