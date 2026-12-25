#!/usr/bin/env python3
"""«Саяхат» стилі: көшедегі сұхбат/челлендж. Кесу, мем сәт, жарқыраған сары жазу, SFX, музыка — бір жоспардан.
  sayahat.py setup
  sayahat.py tap  АТЫ VIDEO [VIDEO ...]      сөз бен әрекетті табады -> .jumys/АТЫ/sayahat.json (жоспардың нобайы)
  sayahat.py esep АТЫ                        жоспарды оқу және тексеру (кескін уақыттарымен)
  sayahat.py raskadrovka АТЫ                 -> Раскадровка/АТЫ_раскадровка.jpg
  sayahat.py render АТЫ [--max-mb 90] [--ulgi] -> Дайын/АТЫ_vN.mp4   (--ulgi: жылдам, кіші өлшемді сынақ)
Толық сипаттама: ../SKILL.md"""
import argparse, math, os, re, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); SKILL = os.path.dirname(HERE); SK = os.path.dirname(SKILL)
sys.path[:0] = [os.path.join(SK, d, "scripts") for d in ("negiz", "muzyka", "kesu")]
import negiz as M
W, H, SR = 1080, 1920, 48000
FONT = os.path.join(SKILL, "fonts", "Montserrat-Italic.ttf")
WHITE, YELLOW, GLOW, SHADE = (255, 255, 255), (255, 244, 38), (255, 128, 16), (58, 34, 6)
FX = {"bw", "freeze"}
KINDS = {"hook", "soz", "tergen"}
MIN_T = {"hook": 1.5, "soz": .5, "tergen": .7}


# ------------------------------------------------------------ жоспар
def path(name): return os.path.join(".jumys", name, "sayahat.json")


class Plan:
    def __init__(self, name):
        if not os.path.exists(path(name)): M.die("жоспар жоқ, алдымен: sayahat.py tap %s <видео>" % name)
        self.name, self.p = name, M.jload(path(name)); self.issues = []
        self.clips, t = [c for c in self.p["clips"] if c.get("keep", True)], 0.
        if not self.clips: M.die("жоспарда бірде-бір клип жоқ")
        self.info = {}
        for c in self.clips:
            f = c["file"]
            if f not in self.info:
                if not os.path.exists(f): M.die("файл жоқ: " + f)
                self.info[f] = M.probe(f)
        self.fps = self.p.get("fps") or (60 if all(rate(f) >= 49 for f in self.info) else 30)
        for i, c in enumerate(self.clips):
            n = "клип %s" % c.get("id", i + 1)
            c.setdefault("id", i + 1); c["speed"] = float(c.get("speed", 1))
            if c.get("fx") and c["fx"] not in FX: self.issues.append("%s: белгісіз fx «%s»" % (n, c["fx"]))
            if c["s"] < 0 or c["s"] >= self.info[c["file"]]["dur"]: self.issues.append("%s: басы видеодан тыс" % n)
            if c.get("fx") == "freeze": d = float(c.get("hold", 1.6))
            else:
                if c["e"] > self.info[c["file"]]["dur"] + .05: self.issues.append("%s: соңы видеодан тыс" % n)
                d = (c["e"] - c["s"]) / c["speed"]
            c["n"] = max(1, round((t + d) * self.fps) - round(t * self.fps))
            if d < .25: self.issues.append("%s: тым қысқа (%.2f с)" % (n, d))
            if float(c.get("zoom", 1)) > 2.6: self.issues.append("%s: zoom %.1f — кадр бұлыңғыр болады" % (n, c["zoom"]))
            c["t0"] = round(t * self.fps) / self.fps; t += d
        self.N = sum(c["n"] for c in self.clips); self.dur = self.N / self.fps
        self.texts, self.sfx, self.mems = [], [], []
        for x in self.p.get("texts", []):
            x = dict(x); x["t"] = self.at(x["t"]); x["e"] = self.at(x["e"]) if "e" in x else x["t"] + x.get("d", 1.2)
            k = x.get("kind", "soz"); x["kind"] = k
            if k not in KINDS: M.die("белгісіз жазу түрі: " + k)
            x["lines"] = x.get("lines") or [x["text"]]
            if x["e"] > self.dur + .02: self.issues.append("жазу «%s»: видео бітіп кетеді" % x["lines"][0])
            if x["e"] - x["t"] < MIN_T[k]: self.issues.append("жазу «%s»: %.2f с — оқып үлгермейді" % (x["lines"][0], x["e"] - x["t"]))
            if k == "hook" and len(x["lines"]) > 2: self.issues.append("hook 2 жолдан аспасын")
            self.texts.append(x)
        self.texts.sort(key=lambda x: x["t"])
        for a, b in zip(self.texts, self.texts[1:]):
            if b["t"] < a["e"] - .02 and abs(ypos(a) - ypos(b)) < .09: self.issues.append("жазулар қабаттасады: «%s» және «%s»" % (a["lines"][0], b["lines"][0]))
        for x in self.p.get("sfx", []): self.sfx.append(dict(x, t=self.at(x["t"])))
        if self.p.get("auto_sfx", True):                                  # жазу мен мем сәттің өз дыбысы; "sfx": false — керек емес, "sfx": "kassa" — басқасы
            for x, t, k in [(x, x["t"], {"hook": "hook", "soz": "pop", "tergen": None}[x["kind"]]) for x in self.texts] + [(c, c["t0"], {"bw": "bum", "freeze": "scratch"}.get(c.get("fx"))) for c in self.clips]:
                k = x.get("sfx", k)
                if k: self.sfx.append({"t": t, "sfx": k})
            for c in self.clips:
                if c.get("fx") == "bw" and c.get("flash", 1): self.sfx.append({"t": c["t0"] + c["n"] / self.fps - .07, "sfx": "flash"})
        for x in self.p.get("mems", []):
            x = dict(x); x["t"] = self.at(x["t"]); x["e"] = self.at(x["e"]) if "e" in x else x["t"] + x.get("d", 1.5)
            if not os.path.exists(x["file"]): M.die("мем файлы жоқ: " + x["file"])
            self.mems.append(x)

    def at(self, v):
        """7.5 — дайын видеоның секунды; "c4@12.3" — id=4 клиптегі бастапқы видеоның 12.3-секунды; "c4" — клип басы; "c4+0.5" — басынан кейін; "c4e" — клип соңы"""
        if not isinstance(v, str): return float(v)
        m = re.fullmatch(r"c(\d+)(?:([@+])(-?[\d.]+)|(e))?", v)
        if not m: M.die("уақыт түсініксіз: %s" % v)
        c = next((c for c in self.clips if str(c["id"]) == m.group(1)), None)
        if not c: M.die("%s: мұндай клип жоқ немесе кесілген" % v)
        d = c["n"] / self.fps
        o = d if m.group(4) else float(m.group(3) or 0) if m.group(2) != "@" else (float(m.group(3)) - c["s"]) / c["speed"]
        if not -.05 <= o <= d + .05: self.issues.append("%s — клиптің сыртында" % v)
        return c["t0"] + M.clamp(o, 0, d)


def rate(f):
    r = M.sh(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate", "-of", "csv=p=0", f]).decode().strip().strip(",").split("/")
    return float(r[0]) / float(r[1] if len(r) > 1 and float(r[1]) else 1)


# ------------------------------------------------------------ жазу
_f = {}
def font(px):
    from PIL import ImageFont
    if px not in _f:
        f = ImageFont.truetype(FONT, px, layout_engine=ImageFont.Layout.RAQM); f.set_variation_by_axes([850]); _f[px] = f
    return _f[px]


LANG = "bg"     # болгар пішіні: Л үшбұрыш (Λ) болып шығады
def ypos(x): return x.get("y", .16 if x["kind"] == "hook" else .3 if x["kind"] == "soz" else .54)
def out3(x): x = M.clamp(x, 0, 1); return 1 - (1 - x) ** 3


class Line:
    """Бір жолдың әріптері: әрқайсысының суреті мен орны"""
    def __init__(self, s, px, fill, maxw):
        from PIL import Image, ImageDraw, ImageFilter
        s = s.upper(); full = lambda p: font(p).getlength(s, language=LANG)
        while full(px) > maxw and px > 28: px -= 2
        self.px, f = px, font(px); self.w = f.getlength(s, language=LANG); self.g = []; pad = int(px * .55)
        for i, ch in enumerate(s):
            if ch == " ": continue
            x = f.getlength(s[:i + 1], language=LANG) - f.getlength(ch, language=LANG); w = f.getlength(ch, language=LANG)
            sz = (int(w) + 2 * pad, int(px * 1.25) + 2 * pad)
            m = Image.new("L", sz); ImageDraw.Draw(m).text((pad, pad), ch, font=f, fill=255, language=LANG)
            sh = Image.new("L", sz); k = max(2, round(px * .045))
            for j in range(1, k + 1): sh.paste(255, (j, j), m)               # көлемді, оңға-төмен түскен көлеңке
            gl = m.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(px * .16)).point(lambda v: min(255, int(v * 1.25)))
            face = Image.new("RGBA", sz, SHADE + (0,)); face.putalpha(sh); top = Image.new("RGBA", sz, fill + (0,)); top.putalpha(m); face.alpha_composite(top)
            g = Image.new("RGBA", sz, GLOW + (0,)); g.putalpha(gl)
            self.g.append({"face": face, "glow": g, "cx": x + w / 2, "sz": sz})


class Text:
    def __init__(self, x):
        self.x = x; k = x["kind"]; ls = x["lines"]
        if k == "hook": sp = [(64, WHITE), (76, YELLOW)] if len(ls) == 2 else [(76, YELLOW)]
        else: sp = [(86 if k == "soz" else 74, YELLOW)] * len(ls)
        z = x.get("size", 1); self.L = [Line(s, int(p * z), WHITE if x.get("color") == "white" else c, 960) for s, (p, c) in zip(ls, sp)]
        self.h = [l.px * 1.02 for l in self.L]; self.cy = ypos(x) * H; self.cx = x.get("x", .5) * W
        half = max(l.w for l in self.L) / 2 + 24; self.cx = M.clamp(self.cx, half, W - half) if half * 2 < W else W / 2
        self.tilt = x.get("tilt", -6 if k == "tergen" else 0); self.cache = {}
        self.st = []
        if x.get("stickers"):
            from PIL import Image
            pos = {1: [(0, -1.05)], 2: [(-.42, -.72), (.42, -.98)], 3: [(-.42, -.8), (0, -1.1), (.42, -.8)]}[min(3, len(x["stickers"]))]
            for s, (px, py) in zip(x["stickers"], pos):
                p = s if os.path.exists(s) else os.path.join(SKILL, "stickers", s + ".png")
                if not os.path.exists(p): M.die("стикер жоқ: %s (бары: %s)" % (s, ", ".join(sorted(q[:-4] for q in os.listdir(os.path.join(SKILL, "stickers")) if q.endswith(".png")))))
                im = Image.open(p).convert("RGBA"); b = im.getbbox(); im = im.crop(b); q = 118 * x.get("stsize", 1) / max(im.size)
                self.st.append((im.resize((int(im.width * q), int(im.height * q)), Image.LANCZOS), px * self.L[0].w, py * self.L[0].px))

    def state(self, t):
        """анимация біткен соң кадр өзгермейді — бір сурет қайта қолданылады"""
        u = t - self.x["t"]; end = {"hook": .62, "soz": .3, "tergen": self.x["e"] - self.x["t"]}[self.x["kind"]]
        return None if u >= end else round(u, 3)

    def image(self, t):
        """(RGBA сурет, x, y)"""
        key = self.state(t)
        if key in self.cache: return self.cache[key]
        from PIL import Image
        u = 9e9 if key is None else key; k = self.x["kind"]
        Y0 = int(self.h[0] * 2.4) if self.st else 70; hh = int(Y0 + sum(self.h) + 90); im = Image.new("RGBA", (W, hh)); face = Image.new("RGBA", (W, hh))
        for sti, (s, dx, dy) in enumerate(self.st):
            a = out3((u - .28 - .05 * sti) / .25)
            if a <= 0: continue
            z = .6 + .4 * a; q = s.resize((max(1, int(s.width * z)), max(1, int(s.height * z)))) if z < 1 else s
            if a < 1: q = q.copy(); q.putalpha(q.getchannel("A").point(lambda v: int(v * a)))
            im.alpha_composite(q, (int(M.clamp(self.cx + dx - q.width / 2, 6, W - q.width - 6)), max(0, int(Y0 + self.L[0].px * .55 + dy + (1 - a) * 40 - q.height / 2))))
        n = sum(len(l.g) for l in self.L); done, y = 0, Y0
        step = self.x.get("step") or M.clamp((self.x["e"] - self.x["t"]) * .62 / max(1, n), .025, .09)
        for l, lh in zip(self.L, self.h):
            for g in l.g:
                off = g["cx"] - l.w / 2; sx = sy = a = 1.; dy = 0
                if k == "hook":       # шеттен ортаға қарай ашылады, жол кеңейеді, әріп қырынан бұрылады
                    e = out3(u / .42); r = abs(off) / (l.w / 2); a = out3((u - (1 - r) * .28) / .16); sx = .15 + .85 * out3((u - (1 - r) * .28) / .26)
                    q = .56 + .44 * e; off *= q; sx *= .75 + .25 * e; sy = .8 + .2 * e
                elif k == "soz":      # әріптер орнында тұрып, кішіден үлкейеді
                    e = out3(u / .24); sx = sy = .45 + .55 * e; a = min(1, u / .05 + .3); dy = l.px * .18 * (1 - e)
                else: a = out3((u - done * step) / .09); off += (1 - a) * 14
                done += 1
                if a <= 0: continue
                for lay, dst in (("glow", im), ("face", face)):
                    s = g[lay]
                    if sx < .995 or sy < .995: s = s.resize((max(1, int(s.width * sx)), max(1, int(s.height * sy))))
                    if a < 1: s = s.copy(); s.putalpha(s.getchannel("A").point(lambda v: int(v * a)))
                    dst.alpha_composite(s, (max(0, int(self.cx + off - s.width / 2)), max(0, int(y + l.px * .62 + dy - s.height / 2))))
            y += lh
        im.alpha_composite(face); top = int(self.cy - Y0)
        if self.tilt: im = im.rotate(-self.tilt, center=(self.cx, Y0 + sum(self.h) / 2), resample=Image.BICUBIC)
        b = im.getbbox() or (0, 0, 1, 1); r = premul(im.crop(b)), b[0], top + b[1]
        self.cache[key] = r
        return r


def premul(im):
    import numpy as np
    a = np.asarray(im, np.float32); al = a[:, :, 3:] / 255
    return (a[:, :, 2::-1] * al, 1 - al)


def blit(fr, img, x, y):
    c, inv = img; h, w = c.shape[:2]; x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    if x1 <= x0 or y1 <= y0: return
    s = (slice(y0 - y, y1 - y), slice(x0 - x, x1 - x)); r = fr[y0:y1, x0:x1]
    r[:] = (r * inv[s] + c[s]).clip(0, 255).astype("uint8")


# ------------------------------------------------------------ кадр
class Clip:
    def __init__(self, c, info, fps):
        self.c, self.fps = c, fps; z = float(c.get("zoom", 1)); self.z = z; self.push = float(c.get("push", 0))
        base = max(W / info["W"], H / info["H"]); k = M.clamp(1 / base, 1, z * (1 + max(0, self.push)))     # сапа жоғалмас үшін үлкен өлшемде оқимыз
        self.w, self.h = [int(round(v * base * k / 2)) * 2 for v in (info["W"], info["H"])]; self.k = k; self.hdr = info["hdr"]

    def vf(self): return (M.hdr_chain() + "," if self.hdr else "") + "scale=%d:%d:flags=bicubic" % (self.w, self.h)

    def frame(self, src, i):
        """i — клип ішіндегі кадр нөмірі"""
        import cv2, numpy as np
        c, u, n = self.c, i / self.fps, self.c["n"] / self.fps; fx = c.get("fx"); z = self.z
        if fx == "bw": z = 1 + (z - 1) * M.ease(u / .3)                   # жылдам жақындап барып тоқтайды
        z *= 1 + self.push * u / max(n, .01)
        s = z / self.k; vw, vh = W / s, H / s
        x = M.clamp(c.get("x", .5) * self.w - vw / 2, 0, max(0, self.w - vw)); y = M.clamp(c.get("y", .42) * self.h - vh / 2, 0, max(0, self.h - vh))
        if abs(s - 1) < 1e-3 and self.w == W and self.h == H: fr = src.copy()
        else: fr = cv2.warpAffine(src, np.float32([[s, 0, -x * s], [0, s, -y * s]]), (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        if fx == "bw":
            a = M.ease((u - .1) / .45); g = cv2.cvtColor(cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
            g = cv2.convertScaleAbs(g, alpha=1.12, beta=-8); fr = cv2.addWeighted(fr, 1 - a, g, a, 0)
        fl = c.get("flash", .07 if fx == "bw" else 0)                     # клип соңындағы ақ жарқ
        if fl and u >= n - fl: fr = cv2.addWeighted(fr, .06, np.full_like(fr, 255), .94, 0)
        return fr


class Mem:
    """Мем сурет/видео: full — толық экран, qalqyma — кадр үстінде секіріп шығады"""
    def __init__(self, x, fps):
        self.x, self.fps = x, fps; self.full = x.get("mode", "qalqyma") == "full"; self.img = self.p = None; self.last = None
        i = M.probe(x["file"]); still = x["file"].lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
        if self.full: k = max(W / i["W"], H / i["H"])
        else: k = W * x.get("w", .55) / i["W"]
        self.w, self.h = max(2, int(i["W"] * k / 2) * 2), max(2, int(i["H"] * k / 2) * 2)
        if still:
            from PIL import Image
            self.img = premul(Image.open(x["file"]).convert("RGBA").resize((self.w, self.h), Image.LANCZOS))

    def draw(self, fr, t):
        import numpy as np
        if self.img: src = self.img
        else:
            if not self.p:
                self.p = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", str(self.x.get("from", 0) + max(0, t - self.x["t"])), "-i", self.x["file"], "-vf", "fps=%d,scale=%d:%d" % (self.fps, self.w, self.h),
                                           "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            b = self.p.stdout.read(self.w * self.h * 3)
            if len(b) == self.w * self.h * 3: self.last = np.frombuffer(b, np.uint8).reshape(self.h, self.w, 3)
            if self.last is None: return
            src = (self.last.astype(np.float32), 0 * self.last[:, :, :1])
        z = 1.
        if not self.full:
            u = t - self.x["t"]; z = M.clamp(1 + .16 * math.exp(-u * 12) * math.sin(u * 30) - math.exp(-u * 22), .05, 1.2)
        if abs(z - 1) > .01:
            import cv2
            sz = (max(1, int(self.w * z)), max(1, int(self.h * z))); inv = np.broadcast_to(np.asarray(src[1], np.float32), (self.h, self.w, 1)).copy()
            src = (cv2.resize(src[0], sz), cv2.resize(inv, sz)[:, :, None])
        h, w = src[0].shape[:2]
        blit(fr, (src[0], np.broadcast_to(src[1], (h, w, 1))), int(W * (.5 if self.full else self.x.get("x", .5)) - w / 2), int(H * (.5 if self.full else self.x.get("y", .3)) - h / 2))

    def close(self):
        if self.p: self.p.stdout.close(); self.p.terminate(); self.p.wait(); self.p = None


def overlay(fr, t, texts, mems):
    for m in mems:
        if m.x["t"] <= t < m.x["e"]: m.draw(fr, t)
        elif m.p: m.close()
    for x in texts:
        if x.x["t"] - 1e-6 <= t < x.x["e"]: i, a, b = x.image(t); blit(fr, i, a, b)


# ------------------------------------------------------------ дыбыс
def sound(P):
    """(дауыс, қорытынды дыбыс, өлшемдер)"""
    import numpy as np, muzyka as Z
    raw = {}; seg = []; f = int(SR * .006); r = np.linspace(0, 1, f, dtype=np.float32)[:, None]; pos = lambda k: round(k * SR / P.fps); k = 0
    for c in P.clips:
        n = pos(k + c["n"]) - pos(k); k += c["n"]
        v = c.get("vol", 0 if c.get("fx") == "freeze" or c["speed"] != 1 else 1)          # баяу мен тоқтаған кадрда дауыс өшеді, орнына мем дыбысы
        if not v or not P.info[c["file"]]["audio"]: seg.append(np.zeros((n, 2), np.float32)); continue
        sp, fl = c["speed"], []
        while sp < .5: fl.append("atempo=0.5"); sp /= .5
        while sp > 2: fl.append("atempo=2"); sp /= 2
        if abs(sp - 1) > 1e-3: fl.append("atempo=%.4f" % sp)
        a = Z.read(c["file"], 2, ",".join(["aresample=async=1:first_pts=0"] + fl), c["s"], c["e"] - c["s"])[:n]
        a = np.concatenate([a, np.zeros((n - len(a), 2), np.float32)]) * v
        a[:f] *= r; a[-f:] *= r[::-1]; seg.append(a)
    v = np.concatenate(seg); wd = os.path.dirname(path(P.name)); src = os.path.join(wd, "dauys.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-", "-af",      # жел мен гуілді алып, дауысты тегіс әрі қатты қылу
                    "highpass=f=90,acompressor=threshold=-22dB:ratio=3.5:attack=6:release=120:makeup=1" + (",afftdn=nr=8:nf=-32" if P.p.get("shu", True) else ""), "-c:a", "pcm_f32le", src], input=v.tobytes(), check=True)
    v = Z.read(src, 2)[:len(v)]; v = np.concatenate([v, np.zeros((pos(P.N) - len(v), 2), np.float32)]); goal = P.p.get("lufs", -11)
    v *= Z.db(M.clamp(goal - 1 - Z.lufs(v), -30, 30)); spd = Z.speech(v); sp = np.repeat(spd, SR // 100); vv = v[:len(sp)][sp]
    vref = float(np.sqrt(np.mean(vv.mean(1) ** 2))) if len(vv) else .15; vl = Z.lufs(vv) if len(vv) > SR else goal - 1
    out = v.copy(); rep = {}
    for m in P.p.get("music") or []:                                                       # фон (бүкіл видео) не мем бөлігі
        if not os.path.exists(m["file"]): M.die("музыка жоқ: " + m["file"])
        a = P.at(m.get("t", 0)); b = P.at(m["e"]) if "e" in m else P.dur; i, j = int(a * SR), min(int(b * SR), len(v)); mem = m.get("mem", "e" in m)
        if j - i < SR // 2: M.die("музыка бөлігі тым қысқа: " + m["file"])
        off = np.zeros(int(np.ceil((j - i) / SR * 100)) + 1, bool) if mem else spd[int(a * 100):]
        x, st = Z.music_track(m["file"], j - i, m.get("from"), off[:(j - i) // (SR // 100)], vl, m.get("below", 1 if mem else 20), 0 if mem else 2)
        if mem: q = int(min(.12 * SR, len(x) // 4)); w = int(min(1.4 * SR, len(x) // 3)); x[-w:] /= np.maximum((np.cos(np.linspace(0, np.pi, w))[:, None] + 1) / 2, .02); x[-q:] *= np.linspace(1, 0, q)[:, None]
        for g in m.get("gaps", []): p, q = int((P.at(g[0]) - a) * SR), int((P.at(g[1]) - a) * SR); x[max(0, p):max(0, q)] = 0
        out[i:j] += x; rep.setdefault("музыка", []).append("%s %.1f–%.1f с" % (os.path.basename(m["file"]), a, b))
    lib = os.path.join(SKILL, "sfx"); S = []
    for x in P.sfx:
        q = os.path.join(lib, x["sfx"] + ".wav"); S.append(dict(x, sfx=q) if os.path.exists(q) else x)
        if not os.path.exists(q) and not os.path.exists(x["sfx"]) and x["sfx"] not in Z.LEVEL: M.die("мұндай SFX жоқ: %s" % x["sfx"])
    for x in S:
        if x["sfx"].endswith(".wav"): x["dB"] = x.get("dB", 0) + {"bum": 9, "hook": 9, "qonyrau": 3, "trombon": 7, "badum": 8, "scratch": 8, "kassa": 5, "stop": 8, "shegirtke": 3, "shapalaq": 3, "qate": 5, "durys": 4, "osu": 3}.get(os.path.basename(x["sfx"])[:-4], 5)
    if S: out += Z.sfx_track(S, len(out), vref)
    out *= Z.db(M.clamp(goal - Z.lufs(out), -12, 12)); wav = os.path.join(wd, "dybys.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-", "-af", "alimiter=limit=0.89:attack=3:release=60:level=0", "-c:a", "pcm_s16le", wav], input=out.astype(np.float32).tobytes(), check=True)
    y = Z.read(wav, 2); rep.update({"жалпы_LUFS": round(Z.lufs(y), 1), "шың": round(float(np.abs(y).max()), 2), "sfx": len(S)}); return wav, rep


# ------------------------------------------------------------ командалар
def cmd_tap(a):
    """әр видеоның сөзі (kesu) + сөзсіз әрекет бөліктері"""
    import kesu
    if os.path.exists(path(a.name)) and not a.jana: M.die("жоспар бар: %s. Қайта жасау үшін --jana (түзетулер өшеді)" % path(a.name))
    os.makedirs(os.path.dirname(path(a.name)), exist_ok=True); clips = []
    for v in a.video:
        nm, wd = M.workdir(v); kj = os.path.join(wd, "kesu.json"); info = M.probe(v); ph = []
        if info["audio"]:
            if not os.path.exists(kj):
                try: kesu.cmd_tap(argparse.Namespace(video=v, lang=a.lang, pauza=.12, zoom=1))
                except SystemExit: print("%s: сөз табылмады, бәрі әрекет деп алынды" % v)
            if os.path.exists(kj): ph = M.jload(kj)["phrases"]
        t = 0.
        for p in ph + [{"s": info["dur"], "e": info["dur"], "end": 1}]:
            if p["s"] - t > 1.2: clips.append({"file": v, "s": round(t + .1, 2), "e": round(p["s"] - .1, 2), "keep": False, "text": "", "why": "СӨЗСІЗ — әрекет болса қалдыр"})
            if p.get("end"): break
            c = {"file": v, "s": round(max(t, p["s"] - .06), 2), "e": round(min(info["dur"], p["e"] + .08), 2), "keep": p["keep"], "text": p["text"], "why": p["why"]}
            clips.append(c); t = p["e"]
    for i, c in enumerate(clips): c["id"] = i + 1
    M.jsave(path(a.name), {"clips": [dict(id=c.pop("id"), **c) for c in clips], "texts": [], "sfx": [], "mems": [], "music": []})
    print("НОБАЙ: %s — %d бөлік" % (path(a.name), len(clips)))
    for i, c in enumerate(clips): print("%s c%d  %.2f–%.2f  %s %s" % ("✅" if c["keep"] else "✂️", i + 1, c["s"], c["e"], c["text"], "(%s)" % c["why"] if c["why"] else ""))


def cmd_esep(a):
    P = Plan(a.name); src = sum(i["dur"] for i in P.info.values())
    print("%d клип, %.1f с (бастапқысы %.1f с), %d кадр/с" % (len(P.clips), P.dur, src, P.fps))
    for c in P.clips: print("  %6.2f  c%s  %s %.2f–%.2f %s %s" % (c["t0"], c["id"], os.path.basename(c["file"]), c["s"], c.get("e", c["s"]), " ".join("%s=%s" % (k, c[k]) for k in ("fx", "zoom", "push", "speed", "hold") if c.get(k) and c[k] != 1), c.get("text", "")[:60]))
    for x in P.texts: print("  жазу %6.2f–%.2f [%s] %s" % (x["t"], x["e"], x["kind"], " / ".join(x["lines"])))
    for x in P.mems: print("  мем  %6.2f–%.2f %s" % (x["t"], x["e"], x["file"]))
    for x in sorted(P.sfx, key=lambda x: x["t"]): print("  sfx  %6.2f %s" % (x["t"], x["sfx"]))
    long = [c for c in P.clips if c["n"] / P.fps > 6]
    if long: P.issues.append("6 секундтан ұзақ клип: %s — зуммен бөл не қысқарт" % ", ".join("c%s" % c["id"] for c in long))
    if not any(x["kind"] == "hook" and x["t"] < .5 for x in P.texts): P.issues.append("басында hook жазуы жоқ")
    print("МӘСЕЛЕЛЕР:\n- " + "\n- ".join(P.issues) if P.issues else "мәселе жоқ")


def still(P, t, texts, mems):
    c = next((c for c in reversed(P.clips) if c["t0"] <= t + 1e-6)); k = Clip(c, P.info[c["file"]], P.fps); i = min(c["n"] - 1, int((t - c["t0"]) * P.fps + .5))
    s = c["s"] + (0 if c.get("fx") == "freeze" else i / P.fps * c["speed"]); src = M.grab(c["file"], min(s, P.info[c["file"]]["dur"] - .1), P.info[c["file"]], (k.w, k.h))
    if src is None: M.die("кадр оқылмады: %s %.2f" % (c["file"], s))
    fr = k.frame(src, i); overlay(fr, t, texts, mems); return fr, c


def cmd_raskadrovka(a):
    from concurrent.futures import ThreadPoolExecutor
    P = Plan(a.name); T = [Text(x) for x in P.texts]; pts = []
    for x in P.texts: pts.append((min(x["e"] - .1, x["t"] + max(.7, (x["e"] - x["t"]) * .8)), "жазу"))
    for x in P.mems: pts.append(((x["t"] + x["e"]) / 2, "мем"))
    for c in P.clips:
        m = c["t0"] + c["n"] / P.fps * .55
        if c.get("fx") or c["speed"] != 1 or float(c.get("zoom", 1)) > 1.2:
            if not any(c["t0"] <= p[0] < c["t0"] + c["n"] / P.fps for p in pts): pts.append((m, {"bw": "ақ-қара", "freeze": "стоп-кадр"}.get(c.get("fx")) or ("баяу" if c["speed"] < 1 else "зум")))
        elif not any(c["t0"] <= p[0] < c["t0"] + c["n"] / P.fps for p in pts): pts.append((m, ""))
    pts.sort(); keep = []
    for p in pts:
        if p[1] or not keep or p[0] - keep[-1][0] > .8: keep.append(p)
    if len(keep) > 32: x = [p for p in keep if not p[1]]; drop = set(x[i] for i in range(0, len(x), 2)); keep = [p for p in keep if p not in drop]
    def one(p):
        ms = [Mem(x, P.fps) for x in P.mems if x["t"] <= p[0] < x["e"]]; r = still(P, p[0], T, ms); [m.close() for m in ms]; return r
    fr = list(ThreadPoolExecutor(4).map(one, keep))
    out = M.sheet([f for f, _ in fr], ["%.1f с %s" % p for p in keep], os.path.join(M.DIRS["sketch"], a.name + "_раскадровка.jpg")); print("РАСКАДРОВКА:", out)
    if P.issues: print("МӘСЕЛЕЛЕР:\n- " + "\n- ".join(P.issues))


def cmd_render(a):
    import numpy as np
    P = Plan(a.name)
    if P.issues: print("ЕСКЕРТУ:\n- " + "\n- ".join(P.issues))
    wav, rep = sound(P); T = [Text(x) for x in P.texts]; ms = [Mem(x, P.fps) for x in P.mems]
    out = os.path.join(os.path.dirname(path(a.name)), "ulgi.mp4") if a.ulgi else M.next_version(a.name); br = min(16000, int(a.max_mb * 8e3 * .93 / P.dur) - 192)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", "%dx%d" % (W, H), "-r", str(P.fps), "-i", "-", "-i", wav, "-map", "0:v", "-map", "1:a"] + (["-vf", "scale=540:-2"] if a.ulgi else []) +
                           ["-c:v", "libx264", "-preset", "ultrafast" if a.ulgi else "veryfast", "-crf", "26" if a.ulgi else "19", "-maxrate", "%dk" % br, "-bufsize", "%dk" % (br * 2), "-pix_fmt", "yuv420p",
                            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    fi = 0
    for c in P.clips:
        k = Clip(c, P.info[c["file"]], P.fps); fz = c.get("fx") == "freeze"; n = k.w * k.h * 3
        vf = k.vf() if fz else "setpts=(PTS-STARTPTS)/%.5f,fps=%d,%s" % (c["speed"], P.fps, k.vf())
        dec = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", "%.3f" % c["s"], "-i", c["file"], "-an", "-vf", vf, "-frames:v", "1" if fz else str(c["n"]), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        src = None
        for i in range(c["n"]):
            if not fz or src is None:
                b = dec.stdout.read(n)
                if len(b) == n: src = np.frombuffer(b, np.uint8).reshape(k.h, k.w, 3)
                elif src is None: M.die("клип оқылмады: c%s" % c["id"])
            fr = k.frame(src, i); overlay(fr, fi / P.fps, T, ms); enc.stdin.write(fr.tobytes()); fi += 1
            if fi % (P.fps * 10) == 0: print("  %d/%d с" % (fi // P.fps, P.dur), flush=True)
        dec.stdout.close(); dec.wait()
    [m.close() for m in ms]; enc.stdin.close()
    if enc.wait(): M.die("жазу сәтсіз")
    o = M.probe(out); print("дыбыс:", rep); print("ДАЙЫН: %s  (%.1f с, %.1f МБ)" % (out, o["dur"], os.path.getsize(out) / 1e6))
    if abs(o["dur"] - P.dur) > .15: print("ЕСКЕРТУ: ұзақтығы күткеннен өзгеше (%.1f)" % P.dur)


def cmd_setup(a):
    import kesu
    sys.argv = ["kesu.py", "setup"]; kesu.main()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest="c", required=True)
    s.add_parser("setup")
    q = s.add_parser("tap"); q.add_argument("name"); q.add_argument("video", nargs="+"); q.add_argument("--lang", default="kk"); q.add_argument("--jana", action="store_true")
    for c in ("esep", "raskadrovka"): s.add_parser(c).add_argument("name")
    q = s.add_parser("render"); q.add_argument("name"); q.add_argument("--max-mb", type=float, default=90); q.add_argument("--ulgi", action="store_true")
    a = p.parse_args(); {"setup": cmd_setup, "tap": cmd_tap, "esep": cmd_esep, "raskadrovka": cmd_raskadrovka, "render": cmd_render}[a.c](a)


if __name__ == "__main__": main()
