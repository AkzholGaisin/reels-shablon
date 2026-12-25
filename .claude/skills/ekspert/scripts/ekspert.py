#!/usr/bin/env python3
"""«Эксперт» стилі, субтитр: жіңішке ақ + ҮЛКЕН ҚАЛЫҢ САРЫ, әріп-әріптеп шығады.
  ekspert.py setup
  ekspert.py prep   VIDEO --text ФАЙЛ [--lang kk]
  ekspert.py plan   VIDEO [--accent "#EEFF00"] [--keep]
  ekspert.py raskadrovka VIDEO
  ekspert.py render VIDEO [--ulgi --sek 12] [--max-mb 90]
Мәтіндегі белгілер:  *сары үлкен*  +ақ үлкен+  #көк жапсырма#  ~қиғаш сары~  | — фразаны осы жерден бөлу"""
import argparse, os, re, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(SK, d, "scripts") for d in ("negiz", "sozder", "muzyka")]
import negiz as M

ACCENT, PLATE = "#EEFF00", (20, 98, 196)
KINDS = {"*": "key", "+": "white", "#": "plate", "~": "quote"}
TOP, MAXW, BOTTOM = 1095, 740, M.SAFE_B       # кеуде тұсы; оң жақта Instagram батырмалары
SPEC = {  # өлшемі, қалыңдығы, әріп аралығы (em), жолдың биіктігі
    "thin": (62, 370, -.055, 62), "key": (96, 800, -.03, 84), "white": (96, 800, -.03, 84),
    "plate": (62, 800, -.02, 88), "quote": (72, 800, -.03, 76)}
BIG = ("key", "white")
RISE, STEP, SPREAD = .24, .035, .34           # бір әріптің шығуы; әріптер арасы; бүкіл сөзге ең көбі


# ------------------------------------------------------------ мәтін және уақыт
def read_text(path):
    raw = open(path, encoding="utf-8").read()
    out, brk = [], False
    for m in re.finditer(r"([*+#~])([^*+#~]+)\1|(\|)|([^\s|*+#~]+)", raw):
        if m.group(3):
            if out: out[-1]["brk"] = True
            continue
        kind = KINDS[m.group(1)] if m.group(1) else "thin"
        for w in (m.group(2) or m.group(4)).split():
            if out and not re.search(r"\w", w): out[-1]["w"] += w
            else: out.append({"w": w, "a": kind})
    return out


# ------------------------------------------------------------ жолдарға бөлу
def font(px, wt): return M.font(px, wt)


def text_of(kind, w):
    if kind in BIG: return M.disp(w).upper()
    if kind == "quote": return w.strip("«»\"“”,.")
    return w


def line_of(kind, items):
    """Жолдың әріптері: [(әріп, x, сөз нөмірі)], ені, px"""
    px, wt, tr, lh = SPEC[kind]
    ws = [text_of(kind, i["w"]) for i in items]
    if kind == "quote": ws[0] = "“" + ws[0]; ws[-1] += "”"
    s = " ".join(ws)
    while True:
        f = font(px, wt)
        width = f.getlength(s) + tr * px * (len(s) - 1)
        if width <= MAXW - (60 if kind == "plate" else 0) or px < 30: break
        px -= 2
    gl, wi = [], 0
    for i, ch in enumerate(s):
        if ch == " ": wi += 1; continue
        gl.append((ch, f.getlength(s[:i + 1]) - f.getlength(ch) + tr * px * i, wi))
    return {"kind": kind, "items": items, "gl": gl, "w": width, "px": px, "lh": round(lh * (px / SPEC[kind][0] if kind in BIG else 1))}


def build_chunks(words):
    lines, chunks = [], []
    def close():
        if lines: chunks.append([l for l in lines]); lines.clear()
    prev = None
    for w in words:
        k = w["a"] or "thin"
        if prev and (prev.get("brk") or w["s"] - prev["e"] > .55 or re.search(r"[.!?…]$", prev["w"])): close()
        same = lines and lines[-1][0] == k
        if same:
            # белгіленген сөз тіркесі мүмкіндігінше бір жолда қалады (әріп сәл кішірейеді)
            fits = line_of(k, lines[-1][1] + [w])["px"] >= SPEC[k][0] * (1 if k == "thin" else .68)
            if k == "thin": fits = fits and len(" ".join(i["w"] for i in lines[-1][1] + [w])) <= 20
        if same and fits: lines[-1][1].append(w)
        else:
            big = sum(1 for l in lines if l[0] != "thin")
            if len(lines) == 3 or (k != "thin" and big and not (k == "plate" and lines[-1][0] in BIG)): close()
            lines.append((k, [w]))
        prev = w
    close()
    out = []
    for c in chunks:
        ws = [w for _, l in c for w in l]
        out.append({"s": ws[0]["s"], "e": ws[-1]["e"], "dark": None, "lines": [{"kind": k, "items": l} for k, l in c]})
    for a, b in zip(out, out[1:]): a["e"] = round(min(b["s"] - .05, a["e"] + .7), 3)
    if out: out[-1]["e"] = round(out[-1]["e"] + .8, 3)
    return out


def layout(info, edit):
    geo, issues = M.Geo(info, edit), []
    for i, ch in enumerate(edit["chunks"]):
        ls = [line_of(l["kind"], l["items"]) for l in ch["lines"]]
        h, hd = sum(l["lh"] for l in ls), geo.head_span(ch["s"], ch["e"])
        top = max(ch.get("y") or TOP, hd[3] + M.GAP if hd else 0)
        if top + h > BOTTOM:
            up = hd[1] - M.GAP - h if hd else 0
            if up >= M.SAFE_T + 10: top = up
            else:
                top = BOTTOM - h
                issues.append("фраза %d (%.1f с): бетке тимейтін орын жоқ" % (i + 1, ch["s"]))
        if min(l["px"] / SPEC[l["kind"]][0] for l in ls) < .6:
            issues.append("фраза %d (%.1f с): жол тым ұзын, әріп кішірейіп кетті — | белгісімен бөл" % (i + 1, ch["s"]))
        ch["_lay"] = {"ls": ls, "top": int(top), "h": h}
    return geo, issues


# ------------------------------------------------------------ сурет салу
class Compositor:
    def __init__(self, info, edit):
        import numpy as np
        self.np, self.info, self.edit, self.cache = np, info, edit, {}
        self.geo, self.issues = layout(info, edit)
        self.acc = M.hex2rgb(edit.get("accent") or ACCENT)

    def bright(self, t):
        return any(s <= t < e for s, e in self.edit.get("bright", []))

    def sprite(self, ch, px, wt, col, blur, slant, shadow):
        """Бір әріп; blur 0..5 — бұлдырлық деңгейі."""
        from PIL import Image, ImageDraw, ImageFilter
        key = (ch, px, wt, col, blur, slant, shadow)
        if key not in self.cache:
            P, f = 26, font(px, wt)
            w, h = int(f.getlength(ch)) + 2 * P + (int(px * .3) if slant else 0), int(px * 1.45) + 2 * P
            m = Image.new("L", (w, h), 0)
            ImageDraw.Draw(m).text((P, P + px), ch, font=f, fill=255, anchor="ls")
            if slant: m = m.transform(m.size, Image.AFFINE, (1, .2, -.2 * (P + px), 0, 1, 0), Image.BICUBIC)
            if blur: m = m.filter(ImageFilter.GaussianBlur(blur * 1.7))
            a = self.np.asarray(m, self.np.float32) / 255
            sh = self.np.asarray(m.filter(ImageFilter.GaussianBlur(7)), self.np.float32) / 255 * .38 if shadow else None
            self.cache[key] = (a[:, :, None], None if sh is None else sh[:, :, None])
        return self.cache[key]

    def put(self, fr, col, a, x, y, k):
        h, w = a.shape[:2]; x0, y0, x1, y1 = max(0, x), max(0, y), min(M.W, x + w), min(M.H, y + h)
        if x1 <= x0 or y1 <= y0 or k <= 0: return
        m = a[y0 - y:y1 - y, x0 - x:x1 - x] * k; r = fr[y0:y1, x0:x1]
        r[:] = (r * (1 - m) + self.np.float32(col[::-1]) * m + .5).astype(self.np.uint8)

    def plate(self, w, h):
        from PIL import Image, ImageDraw
        if ("pl", w, h) not in self.cache:
            m = Image.new("L", (w * 2, h * 2), 0)
            ImageDraw.Draw(m).rounded_rectangle([0, 0, w * 2 - 1, h * 2 - 1], 36, fill=255)
            self.cache["pl", w, h] = self.np.asarray(m.resize((w, h)), self.np.float32)[:, :, None] / 255
        return self.cache["pl", w, h]

    def overlay(self, fr, t):
        for ch in self.edit["chunks"]:
            if not ch["s"] - .05 <= t <= ch["e"]: continue
            lay, draw, y = ch["_lay"], [], ch["_lay"]["top"]
            out = M.ease((ch["e"] - t) / .08)
            for l in lay["ls"]:
                k, px, wt = l["kind"], l["px"], SPEC[l["kind"]][1]
                base = y + round(l["lh"] * .5 + px * .35)
                x0 = M.SUB_CX - l["w"] / 2
                black = self.bright(t) if ch.get("dark") is None else ch["dark"]
                col = (12, 12, 12) if black and k != "plate" else self.acc if k in ("key", "quote") else (255, 255, 255)
                t0 = l["items"][0]["s"] - .05
                if k == "plate":
                    p = M.ease((t - t0) / .18)
                    if p > 0:
                        w, h = int(l["w"] + 52), l["lh"] - 6
                        self.put(fr, PLATE, self.plate(w, h), int(M.SUB_CX - w / 2), int(y + 5 + (1 - p) * 16), p * out)
                step = min(STEP, SPREAD / max(1, len(l["gl"])))
                for i, (c, dx, wi) in enumerate(l["gl"]):
                    # үлкен сөз әріптеп, жіңішке сөз тұтас шығады
                    st = max(t0 + i * step, l["items"][wi]["s"] - .05) if k in BIG else l["items"][wi]["s"] - .05
                    p = M.clamp((t - st) / (RISE if k in BIG else .16), 0, 1)
                    if p <= 0: continue
                    q = 1 - (1 - p) ** 3
                    draw.append((c, px, wt, col, round((1 - q) * 5) if k in BIG else round((1 - q) * 2),
                                 k in ("plate", "quote"), not black and k != "plate",
                                 round(x0 + dx) - 26, round(base - px - 26 + (1 - q) * (34 if k in BIG else 8)), min(1, p * 1.6) * out))
                y += l["lh"]
            sp = [(self.sprite(*d[:7]), d) for d in draw]
            for (a, sh), d in sp:
                if sh is not None: self.put(fr, (0, 0, 0), sh, d[7], d[8] + 3, d[9])
            for (a, sh), d in sp: self.put(fr, d[3], a, d[7], d[8], d[9])
        return fr


# ------------------------------------------------------------ командалар
def bright_spans(video, info, geo, chunks):
    """Жазу тұрған жердің фоны ашық кадрлар (кесуден кесуге дейін): сонда жазу қара болады."""
    import subprocess, numpy as np
    k = 180 / info["W"]
    w, h = 180, int(info["H"] * k) // 2 * 2
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", video, "-vf", (M.hdr_chain() + "," if info["hdr"] else "") +
                          "fps=%d,scale=%d:%d,format=gray" % (M.FPS, w, h), "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    i, shots, prev = 0, [], None
    while True:
        b = p.stdout.read(w * h)
        if len(b) < w * h: break
        t = i / M.FPS; i += 1
        L = next((c["_lay"] for c in chunks if c["s"] - .05 <= t <= c["e"]), {"top": TOP, "h": 200})
        x0, y0, S = geo.view(t)
        f = lambda v, o: max(0, int((o + v / S) * k))
        g = np.frombuffer(b, np.uint8).reshape(h, w)
        m = float(np.median(g[f(L["top"], y0):f(L["top"] + L["h"], y0) + 1, f(220, x0):f(860, x0) + 1]))
        if prev is None or np.abs(g.astype(np.int16) - prev).mean() > 22: shots.append([t, []])
        shots[-1][1].append(m)
        prev = g.astype(np.int16)
    p.wait()
    ends = [x[0] for x in shots[1:]] + [1e9]
    return [[round(x[0] - .01, 3), round(e - .01, 3)] for x, e in zip(shots, ends) if np.median(x[1]) > 160]


def cmd_plan(a):
    name, wd = M.workdir(a.video)
    ep = os.path.join(wd, "ekspert.json")
    if not os.path.exists(os.path.join(wd, "data.json")): M.die("алдымен prep")
    info = M.jload(os.path.join(wd, "data.json"))
    if a.keep and os.path.exists(ep):
        edit = M.jload(ep)
        if edit.get("style") != "ekspert": M.die("бұл ekspert.json басқа стильдікі — --keep қоспа")
        if a.accent: edit["accent"] = a.accent
    else:
        edit = {"style": "ekspert", "accent": a.accent or ACCENT, "base_zoom": 1.0, "pushes": [], "chunks": build_chunks(info["words"])}
    geo, issues = layout(info, edit)
    edit["bright"] = bright_spans(a.video, info, geo, edit["chunks"])
    for i, c in enumerate(edit["chunks"]):
        c.pop("_lay")
        mk = {v: k for k, v in KINDS.items()}
        print("%2d  %5.1f–%5.1f%s  %s" % (i + 1, c["s"], c["e"], " ҚАРА" if c["dark"] or c["dark"] is None and any(x < c["e"] and y > c["s"] for x, y in edit["bright"]) else "", " / ".join(
            mk.get(l["kind"], "") + " ".join(w["w"] for w in l["items"]) + mk.get(l["kind"], "") for l in c["lines"])))
    M.jsave(ep, edit)
    print("ТЕКСЕРУ: бәрі дұрыс" if not issues else "МӘСЕЛЕЛЕР:\n- " + "\n- ".join(issues))


def load(video):
    name, wd = M.workdir(video)
    if not os.path.exists(os.path.join(wd, "ekspert.json")): M.die("алдымен prep, plan")
    info = M.jload(os.path.join(wd, "data.json")); C = Compositor(info, M.jload(os.path.join(wd, "ekspert.json")))
    if C.issues: print("МӘСЕЛЕЛЕР:\n- " + "\n- ".join(C.issues))
    return name, wd, info, C


def cmd_sketch(a):
    name, wd, info, C = load(a.video); F, L = [], []
    for i, c in enumerate(C.edit["chunks"]):
        t = max(c["s"], min(c["e"] - .12, c["lines"][-1]["items"][-1]["s"] + .4)); src = M.grab(a.video, min(t, info["dur"] - .1), info)
        F.append(C.overlay(C.geo.crop(src, t), t)); L.append("%d)  %.1f с" % (i + 1, t))
    for i in range(0, len(F), 18): print("раскадровка: " + M.sheet(F[i:i + 18], L[i:i + 18], os.path.join(M.DIRS["sketch"], "%s_раскадровка_%d.jpg" % (name, i // 18 + 1))))


def cmd_render(a):
    name, wd, info, C = load(a.video); out = os.path.join(wd, "ulgi.mp4") if a.ulgi else M.next_version(name)
    M.render(a.video, info, C.geo, C.overlay, out, a.sek if a.ulgi else None, a.ulgi)
    if info["audio"]:
        import muzyka; q = out + ".tmp.mp4"; muzyka.write(out, muzyka.read(out), q, goal=-14); os.replace(q, out); print("дыбыс: %.1f LUFS" % muzyka.lufs(muzyka.read(out)))
    mb = M.syidyr(out, a.max_mb); print("ДАЙЫН: %s  (%.1f с, %.1f МБ)" % (out, M.probe(out)["dur"], mb))


def cmd_setup(a):
    subprocess.run([sys.executable, M.__file__, "daiynda"], check=True); import sozder; sozder.setup()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest="c", required=True); s.add_parser("setup")
    q = s.add_parser("prep"); q.add_argument("video"); q.add_argument("--text", required=True); q.add_argument("--lang", default="kk")
    q = s.add_parser("plan"); q.add_argument("video"); q.add_argument("--accent"); q.add_argument("--keep", action="store_true"); s.add_parser("raskadrovka").add_argument("video")
    q = s.add_parser("render"); q.add_argument("video"); q.add_argument("--max-mb", type=float, default=90); q.add_argument("--ulgi", action="store_true"); q.add_argument("--sek", type=float, default=12)
    a = p.parse_args(); {"setup": cmd_setup, "prep": lambda a: M.prep(a.video, read_text(a.text), a.lang), "plan": cmd_plan, "raskadrovka": cmd_sketch, "render": cmd_render}[a.c](a)


if __name__ == "__main__": main()
