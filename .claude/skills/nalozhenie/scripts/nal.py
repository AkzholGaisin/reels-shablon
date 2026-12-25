#!/usr/bin/env python3
"""Видеоға наложение салу және интернеттен тегін кадр іздеу.
  nal.py izde "smartphone filming" [--tur video|photo] [--n 6]   -> .jumys/stock/izde.jpg (нөмірлі суреттер)
  nal.py al N [--start 60 --dur 10]
                                                                 -> .jumys/stock/<файл>  (соңғы іздеуден)
  nal.py tekser VIDEO        .jumys/<аты>/nal.json жоспарын тексеру
  nal.py raskadrovka VIDEO   -> Раскадровка/<аты>_наложение.jpg
  nal.py sal VIDEO           -> Видео/<аты>_nal.mp4 (дауыс өзгермейді; субтитрді СОДАН КЕЙІН сал)"""
import argparse, json, math, os, re, subprocess, sys, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(os.path.dirname(SKILL), "negiz", "scripts"))
import negiz as M
W, H, FPS = M.W, M.H, M.FPS
GOLD, DARK = (229, 181, 103), (22, 17, 14)
STOCK = os.path.join(".jumys", "stock")
UA = "reels-shablon/1.0 (short video b-roll search; python)"
IMG = (".jpg", ".jpeg", ".png", ".webp")
TILES = [(35, 35, 38), (52, 52, 56), (147, 147, 155), (62, 44, 36), (110, 84, 62), (39, 48, 84), (48, 78, 120), (130, 24, 40),
         (42, 100, 58), (60, 140, 80), (232, 178, 60), (228, 120, 50), (240, 232, 218), (200, 170, 90)]


def ease(x): return M.ease(x)
def out3(x): return 1 - (1 - M.clamp(x, 0, 1)) ** 3
def spring(x): return 1 - math.exp(-7 * x) * math.cos(11 * x) if x > 0 else 0


# ------------------------------------------------------------ сурет салу құралдары
_f, _c = {}, {}
def font(px, wt=800):
    from PIL import ImageFont
    if (px, wt) not in _f:
        f = ImageFont.truetype(M.FONT, px); f.set_variation_by_axes([wt]); _f[px, wt] = f
    return _f[px, wt]


def text(s, px, wt=800, maxw=880):
    """Мәтін маскасы (0..1); сыймаса кішірейеді"""
    import numpy as np
    from PIL import Image, ImageDraw
    if (s, px, wt, maxw) not in _c:
        p = px
        while font(p, wt).getlength(s) > maxw and p > 20: p -= 2
        f = font(p, wt)
        im = Image.new("L", (int(f.getlength(s)) + 12, int(p * 1.5)), 0)
        ImageDraw.Draw(im).text((6, int(p * 1.12)), s, font=f, fill=255, anchor="ls")
        _c[s, px, wt, maxw] = np.asarray(im, np.float32) / 255
    return _c[s, px, wt, maxw]


def rrect(w, h, r):
    import numpy as np
    from PIL import Image, ImageDraw
    k = ("r", w, h, r)
    if k not in _c:
        im = Image.new("L", (w * 2, h * 2), 0)
        ImageDraw.Draw(im).rounded_rectangle([0, 0, w * 2 - 1, h * 2 - 1], r * 2, fill=255)
        _c[k] = np.asarray(im.resize((w, h)), np.float32) / 255
    return _c[k]


def put(fr, src, a, x, y, k=1.0):
    """src: түс (R,G,B) немесе BGR сурет; a: маска"""
    import numpy as np
    x, y = int(round(x)), int(round(y))
    h, w = a.shape[:2]
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    if x1 <= x0 or y1 <= y0 or k <= 0: return
    al = (a[y0 - y:y1 - y, x0 - x:x1 - x] * k)[:, :, None]
    s = np.float32(src[::-1]) if isinstance(src, tuple) else src[y0 - y:y1 - y, x0 - x:x1 - x].astype(np.float32)
    fr[y0:y1, x0:x1] = (fr[y0:y1, x0:x1] * (1 - al) + s * al).astype(np.uint8)


def ctext(fr, s, px, y, col=(255, 255, 255), wt=800, k=1.0, cx=W // 2, maxw=880):
    a = text(s, px, wt, maxw)
    put(fr, col, a, cx - a.shape[1] / 2, y - a.shape[0] / 2, k)


def cover(img, w, h, z=1.0, cy=.5):
    import cv2, numpy as np
    ih, iw = img.shape[:2]
    s = max(w / iw, h / ih) * z
    return cv2.warpAffine(img, np.float32([[s, 0, (w - iw * s) / 2], [0, s, (h - ih * s) * cy]]), (w, h),
                          flags=cv2.INTER_AREA if s < .7 else cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


class Media:
    """Фото немесе видео; видео қысқа болса, басынан қайталанады"""
    def __init__(self, path, start=0.0, maxside=1920):
        import cv2
        self.p, self.st, self.img, self.proc, self.box = path, start, None, None, None
        if path.lower().endswith(IMG):
            from PIL import Image, ImageOps
            import numpy as np
            im = ImageOps.exif_transpose(Image.open(path)).convert("RGB"); im.thumbnail((2400, 2400))
            self.img = np.asarray(im)[:, :, ::-1].copy(); return
        i = M.probe(path); k = min(1, maxside / max(i["W"], i["H"]))
        self.w, self.h, self.dur, self.hdr = int(i["W"] * k) // 2 * 2, int(i["H"] * k) // 2 * 2, i["dur"], i["hdr"]
        self.at, self.last = None, None

    def frame(self, t):
        """қара жиегі (ескі кино, 16:9 ішіндегі 4:3) кесілген кадр"""
        f = self.raw(t)
        if self.box is None:
            lum = f.max(2)
            c, q = (lum > 40).mean(0) > .04, (lum > 40).mean(1) > .04
            H0, W0 = lum.shape; self.box = (0, H0, 0, W0)
            if c.any() and q.any():
                i, j = c.nonzero()[0], q.nonzero()[0]
                y0, y1, x0, x1 = j[0], j[-1] + 1, i[0], i[-1] + 1
                if (y1 - y0) * (x1 - x0) > .35 * H0 * W0 and (y1 - y0) * (x1 - x0) < .97 * H0 * W0: self.box = (y0 + 4, y1 - 4, x0 + 4, x1 - 4)
        a, b, c, e = self.box
        return f[a:b, c:e]

    def raw(self, t):
        import numpy as np
        if self.img is not None: return self.img
        n = int(((self.st + t) % max(.1, self.dur - .1)) * FPS)
        if self.at is None or n < self.at or n > self.at + FPS:
            self.close()
            self.proc = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", "%.3f" % (n / FPS), "-i", self.p, "-an", "-vf",
                (M.hdr_chain() + "," if self.hdr else "") + "scale=%d:%d,fps=%d,format=bgr24" % (self.w, self.h, FPS),
                "-f", "rawvideo", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            self.at = n - 1
        while self.at < n:
            b = self.proc.stdout.read(self.w * self.h * 3)
            self.at += 1
            if len(b) == self.w * self.h * 3: self.last = np.frombuffer(b, np.uint8).reshape(self.h, self.w, 3)
            elif self.last is None: M.die("оқылмады: " + self.p)
        return self.last

    def close(self):
        if self.proc: self.proc.kill(); self.proc.wait(); self.proc = None


# ------------------------------------------------------------ наложениелер: f(кадр, элемент, өткен уақыт, ұзақтығы, медиа)
def k_kadr(fr, el, t, d, md):
    """толық экран кадр, баяу жақындау"""
    fr[:] = cover(md[0].frame(t), W, H, 1.02 + .08 * t / d, el.get("cy", .5))


def k_jolaq(fr, el, t, d, md):
    """ескі видео: қара фонда шеті иілген жолақ, түссіз"""
    import numpy as np
    h = el.get("h", 640); y0 = (H - h) // 2
    im = cover(md[min(len(md) - 1, int(t / d * len(md)))].frame(t), W, h + 40, 1.03 + .06 * t / d, el.get("cy", .4))
    if not el.get("color"):
        g = im @ np.float32([.114, .587, .299]); im = np.clip(g[:, :, None] * np.float32([1.0, .96, .97]) * .95 + 6, 0, 255)
    x = (np.arange(W) - W / 2) / (W / 2); c = 16 * (1 - x ** 2)
    yy = np.arange(h + 40)[:, None]
    a = np.clip(yy - c[None] - 2, 0, 1) * np.clip(h + 38 - c[None] - yy, 0, 1)
    fr[:] = 5
    put(fr, im, a.astype(np.float32), 0, y0 - 20, ease(t / .15))


def k_san(fr, el, t, d, md):
    """өзі карточкаға кішірейеді → түрлі түсті плиткалар қабырғасы → алтын сан өседі"""
    import cv2, numpy as np
    base = fr.copy()
    p1, z = ease(t / min(.7, d * .22)), ease((t - d * .3) / (d * .5))
    cw = (W + (500 - W) * p1) * (1 / 9.0) ** z       # орталық карточканың ені
    ch, cy = cw * H / W, H / 2 - 40 * p1 * (1 - z)
    fr[:] = np.uint8(DARK[::-1])
    if z > 0:
        rng, pw, phh = np.random.default_rng(7), cw * 1.09, ch + cw * .09
        cols = rng.integers(0, len(TILES), (60, 60))
        nx, ny = int(W / pw / 2) + 2, int(H / phh / 2) + 2
        r = max(1, int(cw * .07)); br = min(1, z * 3)
        for j in range(-ny, ny + 1):
            for i in range(-nx, nx + 1):
                if not i and not j: continue
                c = [int(v * .82 * br + b * (1 - br)) for v, b in zip(TILES[cols[(j + 30) % 60, (i + 30) % 60]][::-1], DARK[::-1])]
                x0, y0 = int(W / 2 + i * pw - cw / 2), int(cy + j * phh - ch / 2); x1, y1 = int(x0 + cw), int(y0 + ch)
                cv2.rectangle(fr, (x0 + r, y0), (x1 - r, y1), c, -1); cv2.rectangle(fr, (x0, y0 + r), (x1, y1 - r), c, -1)
                for q in ((x0 + r, y0 + r), (x1 - r, y0 + r), (x0 + r, y1 - r), (x1 - r, y1 - r)): cv2.circle(fr, q, r, c, -1, cv2.LINE_AA)
    w, h = int(cw), int(ch); r = int(44 * p1 * cw / 500)
    b = max(2, int(5 * p1))
    if p1 > .02: put(fr, GOLD, rrect(w + 2 * b, h + 2 * b, r + b), W / 2 - w / 2 - b, cy - h / 2 - b, p1)
    put(fr, cv2.resize(base, (w, h), interpolation=cv2.INTER_AREA), rrect(w, h, r) if r else np.ones((h, w), np.float32), W / 2 - w / 2, cy - h / 2)
    if el.get("title"): ctext(fr, el["title"], 92, cy - ch / 2 - 90, k=p1 * (1 - ease(z * 5)))
    q = ease((t - d * .42) / .4)
    if q > 0:
        if "vg" not in _c:
            yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
            _c["vg"] = np.exp(-(((xx - 540) / 620) ** 2 + ((yy - 900) / 330) ** 2) ** 1.5) * .88
        put(fr, (10, 8, 7), _c["vg"], 0, 0, q)
        a0, a1 = el.get("from", 0), el["to"]
        v = a0 + (a1 - a0) * out3((t - d * .42) / (d * .4))
        s = "{:,}".format(int(round(v))).replace(",", " ") + el.get("suffix", "")
        ctext(fr, s, 210, 850, GOLD, 800, q)
        if el.get("text"): ctext(fr, el["text"], 64, 1000, (240, 236, 230), 600, ease((t - d * .52) / .3))


def k_tizim(fr, el, t, d, md):
    """өзі бұлдырап, алдына әйнек карточка: белгілер бірінен соң бірі қойылады"""
    import cv2, numpy as np
    k = ease(t / .3) * ease((d - t) / .2)
    sm = cv2.GaussianBlur(cv2.resize(fr, (W // 6, H // 6), interpolation=cv2.INTER_AREA), (0, 0), 5)
    bl = cv2.resize(sm, (W, H), interpolation=cv2.INTER_CUBIC).astype(np.float32) * .55
    fr[:] = (fr * (1 - k) + bl * k).astype(np.uint8)
    it = el["items"]; n = len(it)
    cw, ch = 790, 130 + n * 118
    x0, y0 = (W - cw) // 2, 1030 - ch + int((1 - k) * 40)
    put(fr, (255, 255, 255), rrect(cw + 4, ch + 4, 50), x0 - 2, y0 - 2, .16 * k)
    put(fr, (30, 24, 20), rrect(cw, ch, 48), x0, y0, .78 * k)
    if el.get("title"):
        a = text(el["title"].upper(), 30, 700); put(fr, (200, 194, 186), a, x0 + 48, y0 + 38, k)
    if el.get("counter"):
        c0, c1 = el["counter"][:2]; s = (el["counter"][2] + " " if len(el["counter"]) > 2 else "") + "{:,}".format(int(c0 + (c1 - c0) * ease(t / d) ** 2)).replace(",", " ")
        a = text(s, 32, 700); put(fr, GOLD, a, x0 + cw - 48 - a.shape[1], y0 + 36, k)
    ts = el.get("times") or [el["s"] + d * (.12 + .6 * i / max(1, n - 1 or 1)) for i in range(n)]
    for i, s in enumerate(it):
        q = ease((t - .12 - i * .08) / .25) * k; y = y0 + 112 + i * 118
        c = M.clamp((t + el["s"] - ts[i]) / .3, 0, 1)
        put(fr, (150, 142, 134), rrect(66, 66, 16), x0 + 48, y, q); put(fr, (44, 37, 32), rrect(60, 60, 14), x0 + 51, y + 3, q)
        if c > 0:
            z = max(8, int(66 * min(1.12, spring(c * .6)))); put(fr, GOLD, rrect(z, z, int(z * .24)), x0 + 81 - z / 2, y + 33 - z / 2, min(1, c * 3) * k)
            p = np.float32([[17, 35], [29, 46], [50, 21]]) + (x0 + 48, y); g = ease(c * 1.4)
            a, b = p[0] + (p[1] - p[0]) * min(1, g * 2), p[1] + (p[2] - p[1]) * max(0, g * 2 - 1)
            cv2.line(fr, tuple(map(int, p[0])), tuple(map(int, a)), (24, 28, 34), 7, cv2.LINE_AA)
            if g > .5: cv2.line(fr, tuple(map(int, p[1])), tuple(map(int, b)), (24, 28, 34), 7, cv2.LINE_AA)
        a = text(s, 56, 700, cw - 220); put(fr, (255, 255, 255), a, x0 + 146, y + 33 - a.shape[0] / 2, q * (.55 + .45 * c))


def k_ekran(fr, el, t, d, md):
    """жылы жарық фонда айналып ұшқан экрандар"""
    import cv2, numpy as np
    if "gl" not in _c:
        yy, xx = np.mgrid[0:H // 4, 0:W // 4].astype(np.float32) * 4
        g = np.exp(-(((xx - 540) / 620) ** 2 + ((yy - 960) / 900) ** 2))[:, :, None]
        _c["gl"] = cv2.resize(np.float32([92, 104, 124]) * (1 - g) + np.float32([196, 232, 244]) * g, (W, H)).astype(np.uint8)
    fr[:] = _c["gl"]
    # экрандардың орны: біріншісі ортада, қалғандары айналасына бірінен соң бірі қосылады, камера артқа шегінеді
    P = [(0, 0), (1.06, -.42), (-1.06, .36), (.04, 1.1), (1.1, .68), (-1.08, -.74), (-.02, -1.1), (1.12, -1.52), (-1.1, 1.46)]
    L, cam = [], 900 + 1500 * ease(t / (d * .95))
    for i, (gx, gy) in enumerate(P):
        st = 0 if not i else d * (.1 + .6 * i / len(P))
        if t < st: continue
        u = t - st; k = out3(u / .7)
        ang = .22 * math.sin(t * .8 - .6)                       # бүкіл қабырға баяу бұрылады
        x0, z0 = gx * 700, 160 * abs(gx) * -1 - (1 - k) * 260   # шеттегілер бізге қарай иілген
        L.append((cam + z0 * math.cos(ang) + x0 * math.sin(ang), x0 * math.cos(ang) + (1 - k) * gx * 260, gy * 1180 + 14 * math.sin(t + i * 2),
                  ang - gx * .42, min(1, u / .3), md[i % len(md)], u))
    for z, x, y, yaw, al, m, u in sorted(L, key=lambda q: -q[0]):
        if z < 300: continue
        im = cover(m.frame(u), 432, 768); f, w2, h2 = 1250, 330, 587
        # иілген экран: тік жолақтарға бөліп, әрқайсысын өз тереңдігіне қоямыз
        S = 8; e = np.linspace(-1, 1, S + 1); X = x + w2 * e * math.cos(yaw); Z = z + w2 * e * math.sin(yaw) + 90 * e ** 2
        px, s = W / 2 + f * X / np.maximum(Z, 200), f / np.maximum(Z, 200)
        lay, msk = np.zeros((H, W, 3), np.uint8), np.zeros((H, W), np.uint8)
        for k in range(S):
            if px[k + 1] < 0 or px[k] > W or px[k + 1] - px[k] < 1: continue
            a, b = k * 432 / S, (k + 1) * 432 / S
            top, bot = H / 2 + (y - h2) * s, H / 2 + (y + h2) * s
            q = np.float32([[px[k], top[k]], [px[k + 1], top[k + 1]], [px[k + 1], bot[k + 1]], [px[k], bot[k]]])
            P = cv2.getPerspectiveTransform(np.float32([[a, 0], [b, 0], [b, 768], [a, 768]]), q)
            bx0, bx1 = max(0, int(px[k]) - 1), min(W, int(px[k + 1]) + 2)
            T = np.float32([[1, 0, -bx0], [0, 1, 0], [0, 0, 1]])
            wr = cv2.warpPerspective(im, T @ P, (bx1 - bx0, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            mm = np.zeros((H, bx1 - bx0), np.uint8); cv2.fillConvexPoly(mm, (q - (bx0, 0)).round().astype(np.int32), 255, cv2.LINE_8)
            lay[:, bx0:bx1][mm > 0] = wr[mm > 0]; msk[:, bx0:bx1] |= mm
        ys = np.where(msk.any(1))[0]
        if not len(ys): continue
        r = slice(ys[0], ys[-1] + 1); A = (cv2.blur(msk[r], (3, 3)).astype(np.float32) / 255 * al)[:, :, None]
        sh = M.clamp(1.15 - (z - 800) / 5200, .62, 1)
        fr[r] = (fr[r] * (1 - A) + lay[r] * sh * A).astype(np.uint8)


def k_belgi(fr, el, t, d, md):
    """өзінің алдында белгішелер секіріп шығады"""
    import cv2, numpy as np
    n, sz = len(md), el.get("size", 210); ts = el.get("times") or [el["s"] + .15 + i * .35 for i in range(n)]
    for i, m in enumerate(md):
        u = t + el["s"] - ts[i]
        if u <= 0: continue
        k = spring(u) * ease((d - t) / .15); s = sz * k / 480
        if s < .02: continue
        a = math.radians((-6 if i % 2 == 0 else 6) + 3 * math.sin(t * 2.2 + i)); c, q = math.cos(a) * s, math.sin(a) * s
        cx, cy = W / 2 + (i - (n - 1) / 2) * (sz + 34) - (30 if n > 3 else 0), el.get("y", 1450) + 5 * math.sin(t * 2 + i * 2)
        B = int(sz * .85); T = np.float32([[c, -q, B - 240 * c + 240 * q], [q, c, B - 240 * q - 240 * c]])
        im = cv2.warpAffine(m, T, (2 * B, 2 * B), flags=cv2.INTER_AREA)
        al = im[:, :, 3].astype(np.float32) / 255
        put(fr, (0, 0, 0), cv2.GaussianBlur(al, (0, 0), 12), cx - B, cy - B + 12, .4)
        put(fr, (im[:, :, :3] / np.maximum(al, .01)[:, :, None]).clip(0, 255), al, cx - B, cy - B)


KIND = {"kadr": k_kadr, "jolaq": k_jolaq, "san": k_san, "tizim": k_tizim, "ekran": k_ekran, "belgi": k_belgi}


def belgi_suret(n):
    """өз PNG файлы не эмодзи -> 480x480 жапсырма"""
    from PIL import Image, ImageDraw, ImageFont
    if os.path.exists(n):
        im = Image.open(n).convert("RGBA"); im.thumbnail((480, 480)); q = Image.new("RGBA", (480, 480)); q.alpha_composite(im, ((480 - im.width) // 2, (480 - im.height) // 2)); return q
    q = Image.new("RGBA", (480, 480)); ImageDraw.Draw(q).rounded_rectangle([8, 8, 471, 471], 110, fill=(250, 250, 250, 255))
    f = next((p for p in M.EMOJI if os.path.exists(p)), None)
    if not f: M.die("эмодзи қарпі жоқ: negiz.py daiynda, не PNG файл бер")
    e = Image.new("RGBA", (136, 128)); ImageDraw.Draw(e).text((0, 0), n, font=ImageFont.truetype(f, 109), embedded_color=True); e = e.crop(e.getbbox()); k = 300 / max(e.size)
    e = e.resize((int(e.width * k), int(e.height * k)), Image.LANCZOS); q.alpha_composite(e, ((480 - e.width) // 2, (480 - e.height) // 2)); return q


def load_media(el):
    import numpy as np
    from PIL import Image
    if el["kind"] == "belgi":
        out = []
        for n in el["icons"]:
            a = np.asarray(belgi_suret(n), np.float32).copy()
            a[:, :, :3] *= a[:, :, 3:] / 255     # шеті қараймасы үшін алдын ала көбейтеміз
            out.append(a[:, :, [2, 1, 0, 3]].astype(np.uint8))
        return out
    fs = el.get("files") or ([el["file"]] if el.get("file") else [])
    st = el.get("from", 0) if el["kind"] in ("kadr", "jolaq") else 0
    return [Media(f, st, 960 if el["kind"] == "ekran" else 1920) for f in fs]


# ------------------------------------------------------------ жоспар
def load(video):
    name, wd = M.workdir(video)
    p = os.path.join(wd, "nal.json")
    if not os.path.exists(p): M.die("жоспар жоқ: " + p)
    info = M.probe(video); els = sorted(M.jload(p)["elements"], key=lambda e: e["s"]); bad = []
    for i, e in enumerate(els):
        g = "%d (%s, %.1f с): " % (i + 1, e.get("kind"), e["s"])
        if e.get("kind") not in KIND: bad.append(g + "мұндай түр жоқ"); continue
        d = e["e"] - e["s"]
        if e["s"] < 0 or e["e"] > info["dur"] + .05: bad.append(g + "видеодан шығып кетті")
        if d < {"san": 2.4, "tizim": 1.8, "ekran": 2}.get(e["kind"], .8): bad.append(g + "тым қысқа")
        if i and e["s"] < els[i - 1]["e"] - .001: bad.append(g + "алдыңғысымен қабаттасады")
        fs = e.get("files") or ([e["file"]] if e.get("file") else [])
        if e["kind"] in ("kadr", "jolaq", "ekran") and not fs: bad.append(g + "файл көрсетілмеген")
        if e["kind"] == "ekran" and len(set(fs)) < 3: bad.append(g + "кемінде 3 әртүрлі файл керек")
        bad += [g + "файл жоқ: " + f for f in fs if not os.path.exists(f)]
        if e["kind"] == "san" and "to" not in e: bad.append(g + "to (сан) жоқ")
        if e["kind"] == "tizim" and not 1 <= len(e.get("items", [])) <= 5: bad.append(g + "items 1–5 болуы керек")
        if e["kind"] == "tizim" and e.get("times") and len(e["times"]) != len(e["items"]): bad.append(g + "times саны items санындай емес")
        if e["kind"] == "belgi":
            bad += [g + "белгіше файлы жоқ: " + n for n in e.get("icons", []) if "." in n and not os.path.exists(n)]
            if not 1 <= len(e.get("icons", [])) <= 3: bad.append(g + "icons 1–3 болуы керек")
    full = sum(e["e"] - e["s"] for e in els if e.get("kind") in ("kadr", "jolaq", "san", "ekran"))
    print("наложение: %d, толық экран үлесі %d%%" % (len(els), 100 * full / info["dur"]))
    if full > .5 * info["dur"]: print("ЕСКЕРТУ: видеоның жартысынан көбінде адам көрінбейді")
    if bad: M.die("жоспарды түзет:\n- " + "\n- ".join(bad))
    if abs(info["W"] / info["H"] - W / H) > .02: info["faces"] = M.analyze_faces(video, info)
    else: info["faces"] = []
    return name, wd, info, els


def cmd_sketch(a):
    name, wd, info, els = load(a.video)
    geo = M.Geo(info, {}); sz = (int(info["W"] * geo.s0) // 2 * 2, int(info["H"] * geo.s0) // 2 * 2)
    frames, labels = [], []
    for e in els:
        md, d = load_media(e), e["e"] - e["s"]
        for q in (.3, .85) if e["kind"] in ("kadr", "belgi") else (.15, .5, .9):
            t = e["s"] + d * q; src = M.grab(a.video, t, info, sz)
            fr = geo.crop(src, t); KIND[e["kind"]](fr, e, t - e["s"], d, md)
            frames.append(fr); labels.append("%.1f с  %s" % (t, e["kind"]))
        for m in md: m.close() if isinstance(m, Media) else None
    print("раскадровка: " + M.sheet(frames, labels, os.path.join(M.DIRS["sketch"], name + "_наложение.jpg")))


def cmd_sal(a):
    import numpy as np
    name, wd, info, els = load(a.video)
    geo = M.Geo(info, {}); s = geo.s0
    sw, sh = int(info["W"] * s) // 2 * 2, int(info["H"] * s) // 2 * 2
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", a.video, "-vf", (M.hdr_chain() + "," if info["hdr"] else "") +
                            "scale=%d:%d,fps=%d,format=bgr24" % (sw, sh, FPS), "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    out = os.path.join(M.DIRS["src"], name + "_nal.mp4")
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", "%dx%d" % (W, H), "-r", str(FPS), "-i", "-",
                            "-i", a.video, "-map", "0:v", "-map", "1:a?", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p",
                            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-c:a", "copy", "-movflags", "+faststart", out],
                           stdin=subprocess.PIPE)
    md, i = {}, 0
    while True:
        b = dec.stdout.read(sw * sh * 3)
        if len(b) < sw * sh * 3: break
        t = i / FPS; i += 1
        fr = geo.crop(np.frombuffer(b, np.uint8).reshape(sh, sw, 3), t)
        for k, e in enumerate(els):
            if e["s"] <= t < e["e"]:
                if k not in md: md[k] = load_media(e)
                KIND[e["kind"]](fr, e, t - e["s"], e["e"] - e["s"], md[k])
            elif k in md and t >= e["e"]:
                for m in md.pop(k): m.close() if isinstance(m, Media) else None
        enc.stdin.write(fr.tobytes())
        if i % (FPS * 10) == 0: print("  %d/%d сек" % (i // FPS, info["dur"]), flush=True)
    enc.stdin.close()
    if enc.wait(): M.die("жазу сәтсіз")
    print("ДАЙЫН: %s (%.1f с)" % (out, i / FPS))


# ------------------------------------------------------------ тегін кадр іздеу
def http(url, js=True, tries=3):
    import time
    for k in range(tries):
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"}), timeout=40).read()
            return json.loads(r) if js else r
        except urllib.error.HTTPError as e:
            if e.code != 429 or k == tries - 1: raise
            time.sleep(4 * (k + 1))


def s_pexels(q, tur, n):   # кілтті ортаның қауіпсіз сақтауы өзі қосады, кодта кілт жоқ
    Q = urllib.parse.urlencode({"query": q, "per_page": n, "orientation": "portrait"})
    if tur == "photo":
        return [{"src": "pexels", "id": p["id"], "thumb": p["src"]["medium"], "url": p["src"]["large2x"], "ext": ".jpg", "by": p["photographer"],
                 "lic": "Pexels (тегін)", "page": p["url"]} for p in http("https://api.pexels.com/v1/search?" + Q)["photos"]]
    out = []
    for v in http("https://api.pexels.com/videos/search?" + Q)["videos"]:
        fs = [f for f in v["video_files"] if f.get("width") and f["file_type"] == "video/mp4"]
        if fs:
            f = min(fs, key=lambda f: abs(min(f["width"], f["height"]) - 1080))
            out.append({"src": "pexels", "id": v["id"], "thumb": v["image"], "url": f["link"], "ext": ".mp4", "dur": v["duration"], "by": v["user"]["name"], "lic": "Pexels (тегін)", "page": v["url"]})
    return out


def s_commons(q, tur, n):
    u = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({"action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
        "gsrsearch": ("filetype:video " if tur == "video" else "filetype:bitmap ") + q, "gsrlimit": n * 2, "prop": "imageinfo", "iiprop": "url|size|extmetadata", "iiurlwidth": 480})
    out = []
    for p in sorted(http(u).get("query", {}).get("pages", {}).values(), key=lambda p: p["index"]):
        i = p["imageinfo"][0]; m = i.get("extmetadata", {}); lic = m.get("LicenseShortName", {}).get("value", "")
        if not re.match(r"(?i)cc0|public domain|pd|cc by", lic) or i["size"] > 250e6 or not i.get("thumburl"): continue
        big = tur == "photo" and i["width"] > 1920
        out.append({"src": "wikimedia", "id": p["pageid"], "thumb": i["thumburl"], "url": i["thumburl"].replace("/480px-", "/1920px-") if big else i["url"],
                    "ext": os.path.splitext(urllib.parse.urlparse(i["url"]).path)[1].lower(), "dur": i.get("duration"),
                    "by": re.sub("<[^>]+>", "", m.get("Artist", {}).get("value", "")).strip()[:60], "lic": lic, "page": i["descriptionurl"]})
    return out[:n]


def s_archive(q, tur, n):   # ескі хроника: тек Prelinger қоры (басқа жүктемелерде «еркін» белгісі сенімсіз)
    if tur != "video": return []
    u = "https://archive.org/advancedsearch.php?" + urllib.parse.urlencode({"q": "(%s) AND mediatype:movies AND collection:prelinger" % q,
        "rows": n, "output": "json", "sort[]": "downloads desc"}) + "&fl[]=identifier&fl[]=title&fl[]=creator&fl[]=year"
    out = []
    for d in http(u)["response"]["docs"]:
        I = d["identifier"]
        out.append({"src": "archive", "id": I, "thumb": "https://archive.org/services/img/" + I, "url": None, "ext": ".mp4", "by": str(d.get("creator", ""))[:60],
                    "lic": "қоғамдық меншік", "page": "https://archive.org/details/" + I, "title": d.get("title", "")[:60]})
    return out


def cmd_izde(a):
    import io, numpy as np
    from PIL import Image
    os.makedirs(STOCK, exist_ok=True); res = []
    for nm, f in (("Pexels", s_pexels), ("Wikimedia", s_commons), ("Internet Archive", s_archive)):
        if a.qaydan and a.qaydan.lower() not in nm.lower(): continue
        try: r = f(a.soz, a.tur, a.n); res += r; print("%s: %d" % (nm, len(r)))
        except Exception as e:
            c = getattr(e, "code", None)
            print("%s: %s" % (nm, "кілт жоқ немесе дұрыс емес" if nm == "Pexels" and c in (401, 403) else "жауап бермеді (%s)" % (c or e)))
    fr, lb, ok = [], [], []
    for r in res:
        try: im = np.asarray(Image.open(io.BytesIO(http(r["thumb"], False))).convert("RGB"))[:, :, ::-1]
        except Exception: continue
        h, w = im.shape[:2]; k = min(270 / w, 480 / h); c = np.full((480, 270, 3), 40, np.uint8)
        im = np.asarray(Image.fromarray(im.copy()).resize((max(1, int(w * k)), max(1, int(h * k))))); y, x = (480 - im.shape[0]) // 2, (270 - im.shape[1]) // 2
        c[y:y + im.shape[0], x:x + im.shape[1]] = im
        ok.append(r); fr.append(c); lb.append("№%d %s%s" % (len(ok), r["src"], " %dс" % r["dur"] if r.get("dur") else ""))
    if not ok: M.die("ештеңе табылмады — ағылшынша, қысқарақ сөзбен ізде")
    M.jsave(os.path.join(STOCK, "izde.json"), ok)
    for i, r in enumerate(ok): print("№%d  %s | %s | %s | %s" % (i + 1, r["src"], r["lic"], r["by"], r["page"]))
    print("суреттер: " + M.sheet(fr, lb, os.path.join(STOCK, "izde.jpg")))


def cmd_al(a):
    L = M.jload(os.path.join(STOCK, "izde.json"))
    if not 1 <= a.n <= len(L): M.die("мұндай нөмір жоқ")
    r = L[a.n - 1]; url = r["url"]
    if not url:
        fs = [f for f in http("https://archive.org/metadata/%s/files" % r["id"])["result"] if f["name"].lower().endswith(".mp4") and float(f.get("size", 0)) < 400e6]
        if not fs: M.die("бұл жазбада жарамды файл жоқ")
        url = "https://archive.org/download/%s/%s" % (r["id"], urllib.parse.quote(max(fs, key=lambda f: float(f["size"]))["name"]))
    cut = a.dur > 0 and r["ext"] not in IMG
    p = os.path.join(STOCK, "%s_%s%s%s" % (r["src"], re.sub(r"\W+", "_", str(r["id"])), "_%d" % a.start if cut else "", ".mp4" if cut else r["ext"]))
    if not os.path.exists(p):
        if cut:   # ұзын фильмнен тек керек бөлігін аламыз
            q = subprocess.run(["ffmpeg", "-v", "error", "-y", "-user_agent", UA, "-ss", str(a.start), "-i", url, "-t", str(a.dur), "-an", "-c:v", "libx264",
                                "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", p + ".part.mp4"], stderr=subprocess.PIPE)
            if q.returncode: M.die("жүктелмеді: " + q.stderr.decode()[-300:])
            os.replace(p + ".part.mp4", p)
        else:
            q = subprocess.run(["curl", "-sfL", "--retry", "3", "-m", "400", "-A", UA, "-o", p + ".part", url])
            if q.returncode: M.die("жүктелмеді (curl %d)" % q.returncode)
            os.replace(p + ".part", p)
    c = os.path.join(STOCK, "avtorlar.json"); A = M.jload(c) if os.path.exists(c) else {}
    A[p] = {k: r[k] for k in ("by", "lic", "page")}; M.jsave(c, A)
    print("%s | авторы: %s | %s%s" % (p, r["by"], r["lic"], "  ← caption-да авторын көрсету МІНДЕТТІ" if r["lic"].lower().startswith("cc by") else ""))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); sp = p.add_subparsers(dest="c", required=True)
    q = sp.add_parser("izde"); q.add_argument("soz"); q.add_argument("--tur", choices=["video", "photo"], default="video"); q.add_argument("--n", type=int, default=6); q.add_argument("--qaydan")
    q = sp.add_parser("al"); q.add_argument("n", type=int); q.add_argument("--start", type=float, default=0); q.add_argument("--dur", type=float, default=0)
    for c in ("tekser", "raskadrovka", "sal"): sp.add_parser(c).add_argument("video")
    a = p.parse_args()
    {"izde": cmd_izde, "al": cmd_al, "tekser": lambda a: (load(a.video), print("ТЕКСЕРУ: бәрі дұрыс")), "raskadrovka": cmd_sketch, "sal": cmd_sal}[a.c](a)


if __name__ == "__main__": main()
