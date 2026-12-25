#!/usr/bin/env python3
"""«Сату» стилі, әмбебап движок: субтитр + бастың артындағы сөз + ақ графика экрандар + белгілер + кадр + SFX + музыка, бір жоспардан.
  satu.py setup
  satu.py prep VIDEO --text ФАЙЛ        сөздердің уақыты, бет  (таза, паузасы кесілген видео)
  satu.py plan VIDEO [--stil СТИЛЬ.json] [--keep]   -> .jumys/<аты>/satu.json; --keep — қолмен түзетілген субтитрді сақтайды
  satu.py raskadrovka VIDEO             -> Раскадровка/<аты>_раскадровка_N.jpg
  satu.py render VIDEO [--ulgi] [--max-mb 90]
Мәтіндегі белгілер: *сары үлкен*  +ақ үлкен+  ^бастың артында^  | — фразаны бөлу"""
import argparse, json, os, re, shutil, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); SK = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(SK, d, "scripts") for d in ("negiz", "sozder", "nalozhenie", "muzyka")]
import negiz as M
W, H, FPS = M.W, M.H, M.FPS
K = 1                           # шығыс масштабы: 2 = 4K (2160x3840); орналасу әрқашан 1080x1920 бойынша
BOT = 1600                      # субтитрдің ең төменгі шегі (оң жағы 905-тен аспайды)
KINDS = {"*": "key", "+": "white", "^": "beh"}
SCR = ("tekst", "kartochka", "galereya", "komplekt", "salystyru", "syilyq", "jol")


# ------------------------------------------------------------ мәтін -> сөздер -> фразалар
def read_text(path):
    out = []
    for m in re.finditer(r"([*+^])([^*+^]+)\1|(\|)|([^\s|*+^]+)", open(path, encoding="utf-8").read()):
        if m.group(3):
            if out: out[-1]["brk"] = True
            continue
        k = KINDS[m.group(1)] if m.group(1) else "thin"
        ws = (m.group(2) or m.group(4)).split()
        for i, w in enumerate(ws):
            if out and not re.search(r"\w", w): out[-1]["w"] += w; continue
            out.append({"w": w, "a": k})
            if k != "thin": out[-1]["g"] = i          # бір белгінің ішіндегі реті
    return out


def cmd_prep(a): M.prep(a.video, read_text(a.text), a.lang)


def clean(w): return M.disp(w).strip("«»\"“”")
def qatar_of(words, sub):
    """қатар: 1–2 жолдық фраза, айтылып жатқан сөзі бөлектеледі; bir: экранда бір-ақ сөз"""
    out, L = [], []; n, ch = (1, 99) if sub["tur"] == "bir" else (sub.get("soz", 5), sub.get("arip", 30))
    def close():
        if L: out.append({"s": L[0]["s"], "e": L[-1]["e"], "words": list(L)}); L.clear()
    def jetim():
        """соңында жалғыз сөз қалмасын: алдыңғы фразадан бір сөз береді"""
        if n > 2 and len(out) > 1 and len(out[-1]["words"]) == 1 and len(out[-2]["words"]) > 2 and not out[-1]["words"][0]["b"]:
            w = out[-2]["words"].pop(); out[-1]["words"].insert(0, w); out[-1]["s"] = w["s"]; out[-2]["e"] = out[-2]["words"][-1]["e"]
    prev, jana = None, True
    for w in words:
        if w["a"] == "beh": close(); jetim(); prev = w; continue
        oi = bool(prev) and (prev["a"] == "beh" or prev.get("brk") or w["s"] - prev["e"] > .5 or re.search(r"[.!?…]$", prev["w"]))
        if oi: close(); jetim(); jana = True
        elif L and (len(L) >= n or sum(len(x["w"]) + 1 for x in L) + len(w["w"]) > ch): close()
        L.append({"w": M.disp(w["w"]), "s": w["s"], "e": w["e"], "k": w["a"], "b": jana}); prev, jana = w, False
    close(); jetim()
    for x, y in zip(out, out[1:] + [None]): x["e"] = round(min(x["e"] + .45, y["s"] - .01 if y else 1e9), 3)
    return out


def chunks_of(words):
    """блок: жіңішке / ҮЛКЕН / жіңішке; ^сөз^ бөлек қабатқа кетеді"""
    out, beh, L, prev = [], [], [], None
    def close():
        if L: out.append({"s": L[0]["words"][0]["s"], "e": L[-1]["words"][-1]["e"], "lines": [dict(l) for l in L]}); L.clear()
    for w in words:
        k = w["a"]; it = {"w": clean(w["w"]) if k != "thin" else M.disp(w["w"]), "s": w["s"]}; it["e"] = w["e"]
        if prev and (prev.get("brk") or w["s"] - prev["e"] > .55 or re.search(r"[.!?…]$", prev["w"])): close()
        prev = w
        if k == "beh":
            if w.get("g") and beh: beh[-1]["text"] += " " + it["w"]; beh[-1]["e"] = max(beh[-1]["e"], w["e"] + .5)
            else: beh.append({"text": it["w"], "s": w["s"], "e": max(w["e"] + .5, w["s"] + 1.5)})
            close(); continue
        big = any(l["k"] != "thin" for l in L); n = sum(len(i["w"]) + 1 for i in L[-1]["words"]) if L else 0
        if L and L[-1]["k"] == k and (n + len(w["w"]) <= (15 if k != "thin" else 20) or w.get("g")): L[-1]["words"].append(it); continue
        if len(L) == 3 or (k != "thin" and big): close()
        L.append({"k": k, "words": [it]})
    close()
    for x, y in zip(out, out[1:] + [None]): x["e"] = round(min(x["e"] + .6, y["s"] - .1 if y else 1e9), 3)
    for x, y in zip(beh, beh[1:]): x["e"] = round(min(x["e"], y["s"] - .05), 3)
    return out, beh


# ------------------------------------------------------------ уақыт: 12.5 не "@17", "@17+0.3", "@17e"
def tm(v, words):
    if isinstance(v, (int, float)): return float(v)
    m = re.fullmatch(r"@(\d+)(e?)([+-][\d.]+)?", v.replace(" ", ""))
    if not m or not 1 <= int(m.group(1)) <= len(words): M.die("уақыт дұрыс емес: %r (мысалы 12.5, \"@17\", \"@17e+0.2\")" % v)
    return words[int(m.group(1)) - 1]["e" if m.group(2) else "s"] + float(m.group(3) or 0)


def cmd_plan(a):
    name, wd = M.workdir(a.video); dp, ep = os.path.join(wd, "data.json"), os.path.join(wd, "satu.json")
    if not os.path.exists(dp): M.die("алдымен prep")
    info = M.jload(dp); ch, beh = chunks_of(info["words"])
    ed = M.jload(ep) if os.path.exists(ep) else {"font": "oswald", "accent": "#EEFF00", "screens": [], "badges": [], "broll": [], "pushes": [], "sfx": [], "music": None}
    if a.stil:                                        # стиль файлы (stil.json): түс, қаріп, субтитр түрі, дыбыс т.б.
        st = M.jload(a.stil); st.pop("aty", None); st.pop("_", None); ed.update(st)
    if ed.get("sub", {}).get("tur") in ("qatar", "bir"): ch = qatar_of(info["words"], ed["sub"])
    if not (a.keep and "chunks" in ed): ed["chunks"], ed["behind"] = ch, beh
    M.jsave(ep, ed)
    print("СӨЗДЕР (нөмірі @N болып уақытқа қойылады):")
    for i in range(0, len(info["words"]), 8): print("  " + "  ".join("%d:%s(%.1f)" % (i + j + 1, w["w"], w["s"]) for j, w in enumerate(info["words"][i:i + 8])))
    P, _ = resolve(a.video)
    mk = {"key": "*", "white": "+", "thin": ""}
    print("ФРАЗАЛАР:")
    for i, c in enumerate(P["chunks"]): print("%2d %6.1f–%.1f%s  %s" % (c["n"] + 1, c["s"], c["e"], " ҚАРА" if c.get("dark") else "", " ".join(w["w"] for w in c["words"]) if "words" in c else " / ".join(mk[l["k"]] + " ".join(w["w"] for w in l["words"]) + mk[l["k"]] for l in c["lines"])))
    for b in P["behind"]: print("АРТТА %.1f–%.1f  %s" % (b["s"], b["e"], b["text"]))
    for k in ("screens", "badges", "broll"):
        for e in P[k]: print("%s %.1f–%.1f  %s" % (k, e["s"], e["e"], e.get("kind", e.get("file"))))


# ------------------------------------------------------------ жоспарды экранға орналастыру
def clampy(y, h): return M.clamp(y, M.SAFE_T + h / 2, BOT - h / 2)


def resolve(video):
    import numpy as np
    name, wd = M.workdir(video); info, P = M.jload(os.path.join(wd, "data.json")), M.jload(os.path.join(wd, "satu.json"))
    ws, dur, bad = info["words"], info["dur"], []; mont = P.get("font") == "mont"
    P["fps"], P["dur"] = FPS, dur; P["keypx"] = P.get("keypx") or (88 if mont else 112); P.setdefault("accent", "#EEFF00")
    for k in ("screens", "badges", "broll", "behind"):
        L = P.setdefault(k, [])
        for i, e in enumerate(L):
            g = "%s %d: " % (k, i + 1); e["s"], e["e"] = tm(e["s"], ws), min(tm(e["e"], ws), dur)
            if e["e"] - e["s"] < (1.6 if k == "screens" else .7): bad.append(g + "%.1f с — тым қысқа" % (e["e"] - e["s"]))
            for f in [e.get("file"), e.get("src")] + [x.get("src") for x in e.get("items", []) if isinstance(x, dict)]:
                if f and not os.path.exists(f): bad.append(g + "файл жоқ: " + f)
            if k == "screens":
                if e.get("kind") not in SCR: bad.append(g + "түрі: " + ", ".join(SCR)); continue
                n = {"syilyq": 2, "jol": 1, "tekst": 0}.get(e["kind"], len(e.get("items", [])))
                e["times"] = [tm(t, ws) for t in e.get("times", [])] or [e["s"] + (e["e"] - e["s"]) * (.18 + .6 * j / max(1, n)) for j in range(n)]
                if len(e["times"]) != n: bad.append(g + "times саны %d болуы керек" % n)
                if any(not e["s"] <= t < e["e"] for t in e["times"]): bad.append(g + "times экран уақытынан шығып кетті")
                if e["kind"] in ("kartochka", "komplekt", "galereya", "salystyru") and not 1 <= n <= (2 if e["kind"] == "salystyru" else 6 if e["kind"] == "galereya" else 4): bad.append(g + "items саны сыймайды")
                if e["kind"] == "syilyq" and "price" not in e: bad.append(g + "price жоқ")
                if e["kind"] == "galereya" and any(not x.get("src") for x in e["items"]): bad.append(g + "әр items-ке src (фото) керек")
                e.setdefault("trans", "baspaldaq" if mont else "jaryq"); e.setdefault("out", "jogary" if mont else "jaryq")
        L.sort(key=lambda e: e["s"])
        if k in ("screens", "broll"):
            for x, y in zip(L, L[1:]):
                if y["s"] < x["e"] - .01: bad.append("%s: %.1f және %.1f с қабаттасады" % (k, x["s"], y["s"]))
    if bad: M.die("жоспарды түзет:\n- " + "\n- ".join(bad))
    pu = [dict(p, s=tm(p["s"], ws), e=tm(p["e"], ws)) for p in P.get("pushes", [])]
    if P.get("zoom_kesu"):                            # әр екінші сөйлемде кадр бірден жақындайды (кесілгендей көрінеді)
        z, on, L = P["zoom_kesu"], False, [0] + [w["s"] for q, w in zip(ws, ws[1:]) if re.search(r"[.!?…]$", q["w"]) or q.get("brk") or w["s"] - q["e"] > .5] + [dur]
        for x, y in zip(L, L[1:]):
            if on: pu.append({"s": x - .04, "e": y - .04, "z": z, "tez": 1})
            on = not on
    geo, iss = M.Geo(info, {"pushes": pu, "base_zoom": P.get("base_zoom", 1)}), []
    for x in P["broll"]:       # кадрдағы беттің астына не үстіне
        if "y" not in x:
            q = [z for z in track(x, 5) if z]; lo, hi = (min(z[1] for z in q), max(z[1] + z[3] for z in q)) if q else (0, 0)
            x["y"] = 1150 if hi < 1130 else int(hi + 20) if hi < 1320 else 260 if lo > 520 else 1450
    # субтитр
    keep, last = [], None
    for n, c in enumerate(P["chunks"]):
        c = dict(c, n=n); mid = (c["s"] + c["e"]) / 2
        cov = [x for x in P["screens"] if x["s"] < c["e"] and x["e"] > c["s"]]; drop = False
        for x in cov:
            if x["s"] <= mid < x["e"]:
                if not x.get("sub"): drop = True
                c.update(scr=1); c["e"] = min(c["e"], x["e"] - (.32 if x.get("out") == "jogary" else 0)); c["s"] = max(c["s"], x["s"] + (.35 if x.get("trans") == "baspaldaq" else .1))
            elif x["e"] <= mid: c["s"] = max(c["s"], x["e"] + .05)
            else: c["e"] = min(c["e"], x["s"])
        if drop or c["e"] - c["s"] < .15: continue
        if "words" in c:                              # қатар / бір сөз
            S = P["sub"]; hd = geo.head_span(c["s"], c["e"]); px = S.get("px", 76); hh = px * 1.25 * (1 if S["tur"] == "bir" or S.get("jol") == 1 else 2)
            y = c.get("y") or S.get("y") or clampy(max(hd[3] + M.GAP + hh / 2, 1050) if hd else 1250, hh)
            if c.get("scr"): y = 1480
            if hd and not c.get("scr") and y - hh / 2 < hd[3] - 10 and y + hh / 2 > hd[1] + 60: iss.append("фраза %d (%.1f с): субтитр бетке түседі, sub.y өзгерт" % (n + 1, c["s"]))
            c.update(y=int(y), x0=90, x1=S.get("x1", 905 if y + hh / 2 > M.LOW_Y else 990), _auto=False); keep.append(c); continue
        h = sum(66 if l["k"] == "thin" else P["keypx"] * 1.08 + 6 for l in c["lines"])
        br = next((x for x in P["broll"] if x["s"] <= mid < x["e"]), None)
        if c.get("scr"): d = dict(al="orta", y=1360, x0=90, x1=905, dark=True)
        elif br: d = dict(al="sol", y=br["y"], x0=110, x1=905, dark=False)
        else:
            hd = geo.head_span(c["s"], c["e"]); y = max(hd[3] + M.GAP, 780) if hd else 1000
            if last and abs(y - last) < 40 and y <= last: y = last           # фразадан фразаға секірмесін
            last = y
            if y + h > BOT: iss.append("фраза %d (%.1f с): бет астында орын аз" % (n + 1, c["s"])); y = BOT - h
            d = dict(al=("sol", "ong", "orta")[n % 3], y=y, x0=90, x1=905 if y + h > M.LOW_Y else 980, dark=False)
        for k, v in d.items(): c.setdefault(k, v)
        if c.get("dark") is None: c["dark"] = d["dark"]
        c["y"] = int(c["y"]); c["maxw"] = c["x1"] - c["x0"]; c["_auto"] = not (br or c.get("scr")); keep.append(c)
    P["chunks"] = keep
    # фоны ашық жерде жазу қара болады
    for c in keep:
        if c["_auto"] and "dark" not in M.jload(os.path.join(wd, "satu.json"))["chunks"][c["n"]]:
            t = (c["s"] + c["e"]) / 2; src = M.grab(video, t, info)
            if src is not None:
                g = geo.crop(src, t)[c["y"]:c["y"] + 260, 120:880]; c["dark"] = bool(np.median(g @ np.float32([.114, .587, .299])) > 172)
    for b in P["behind"]:
        ts = [hair_top(video, geo, info, b["s"] + (b["e"] - b["s"]) * q) for q in (.2, .5, .8)]; ts = sorted(x for x in ts if x is not None)
        b["head"] = ts[len(ts) // 2] if ts else 500
        if b["head"] < 300 and len(b["text"]) < 9: iss.append("«%s» (%.1f с): бас тым жоғары, артындағы сөз көбіне жабылып қалады" % (b["text"], b["s"]))
        for x in P["screens"] + P["broll"]:
            if x["s"] < b["e"] and x["e"] > b["s"]: iss.append("«%s»: экран/кадрмен қабаттасады (%.1f с)" % (b["text"], b["s"])); break
    for b in P["badges"]:
        hd = geo.head_span(b["s"], b["e"]); w = 260 if b["kind"] == "tabaq" else 200; sol = b.get("jaq", "sol") == "sol"
        if "x" not in b: b["x"] = (max(80, (hd[0] if hd else 380) - w - 60) if sol else min(980 - w, (hd[2] if hd else 700) + 60))
        if "y" not in b: b["y"] = max(240, (hd[1] if hd else 400) + 20)
        if hd and b["x"] < hd[2] - 50 and b["x"] + w > hd[0] + 50 and b["y"] < hd[3] and b["y"] + 220 > hd[1]: iss.append("белгі «%s» (%.1f с) бетке тиеді — x/y бер" % (b.get("text", b.get("icon", "")), b["s"]))
    P["flashes"] = [{"t": x["s"]} for x in P["screens"] + P["broll"] if x.get("trans", "") == "jaryq"] + [{"t": x["e"]} for x in P["screens"] + P["broll"] if x.get("out", "") == "jaryq" and x["e"] < dur - .2]
    P["trackers"] = [{"s": x["s"], "e": x["e"], "boxes": track(x)} for x in P["broll"] if x.get("treker")]
    if iss: print("МӘСЕЛЕЛЕР:\n- " + "\n- ".join(iss))
    else: print("ТЕКСЕРУ: бәрі дұрыс")
    full = sum(x["e"] - x["s"] for x in P["screens"] + P["broll"])
    if full > .5 * dur: print("ЕСКЕРТУ: видеоның %d%%-ында адам көрінбейді" % (100 * full / dur))
    return P, (name, wd, info, geo)


def hair_top(video, geo, info, t):
    """шаштың/бас киімнің нақты төбесі, кадр координатасында"""
    import numpy as np
    src, h = M.grab(video, t, info), geo.head(t)
    if src is None or not h: return None
    a = M.adam().mask(geo.crop(src, t)); c = (h[0] + h[2]) / 2
    r = np.where((a[:int(h[3]), int(max(0, c - 50)):int(min(W, c + 50))] > .5).mean(1) > .5)[0]
    return float(r[0]) if len(r) else None


def bfr(el, t, md, raw=False):
    """B-roll кадры, толық экран"""
    import numpy as np, nal
    fr = np.zeros((H, W, 3), np.uint8); nal.KIND["kadr"](fr, dict(el, kind="kadr"), t - el["s"], el["e"] - el["s"], md); return fr


def track(el, step=1):
    """B-roll ішіндегі беттің орны, кадр сайын (жасыл бақылау рамкасы үшін)"""
    import cv2, nal
    det, md, out, p = cv2.FaceDetectorYN.create(M.FACE_MODEL, "", (360, 640), .6, .3, 500), nal.load_media(dict(el, kind="kadr")), [], None
    for i in range(0, int((el["e"] - el["s"]) * FPS) + 1, step):
        r = det.detect(cv2.resize(bfr(el, el["s"] + i / FPS, md), (360, 640)))[1]
        if r is not None and len(r):
            x, y, w, h = [float(v) * 3 for v in max(r, key=lambda q: q[2] * q[3])[:4]]; q = [x - w * .25, y - h * .25, w * 1.5, h * 1.45]
            p = q if p is None else [a * .65 + b * .35 for a, b in zip(p, q)]
        out.append(p)
    return out


class Comp:
    def __init__(self, P, info, geo):
        import numpy as np, cv2, grafika
        self.np, self.cv, self.P, self.info, self.geo, self.md, self.pa, self.g2 = np, cv2, P, info, geo, {}, None, grafika.Sahna(P, K)
        k = P.get("vinetka", .45); y = np.linspace(0, 1, H * K, dtype=np.float32); self.g = (1 - k * np.clip((y - .5) / .5, 0, 1) ** 1.3)[:, None, None]

    def frame(self, src, t):
        import nal
        np, el = self.np, next((x for x in self.P["broll"] if x["s"] <= t < x["e"]), None)
        if el:
            k = el["s"]
            if k not in self.md: self.md = {k: nal.load_media(dict(el, kind="kadr"))}
            fr = bfr(el, t, self.md[k])
            if K > 1: fr = self.cv.resize(fr, (W * K, H * K), interpolation=self.cv.INTER_CUBIC)
        else:
            clean = self.geo.crop(src, t, K); fr = clean.copy()
            if self.g2.behind(fr, t):
                sm = clean if K == 1 else self.cv.resize(clean, (W, H), interpolation=self.cv.INTER_AREA)
                a = self.cv.GaussianBlur(np.clip((M.adam().mask(sm) - .35) / .3, 0, 1), (0, 0), 1.2)
                if self.pa is not None: a = .6 * a + .4 * self.pa
                self.pa = a
                if K > 1: a = self.cv.resize(a, (W * K, H * K), interpolation=self.cv.INTER_LINEAR)
                a = a[:, :, None]; fr = (fr * (1 - a) + clean * a).astype(np.uint8)
            else: self.pa = None
            fr = (fr * self.g).astype(np.uint8)
        fr = clean = self.boyau(fr); fr, scr = self.g2.screen(fr, t)
        if scr and self.P.get("dongelek") and not el: fr = self.dongelek(fr, clean, t, scr)
        return self.g2.front(fr if fr.flags.writeable and fr is not clean else fr.copy(), t)

    def boyau(self, fr):
        """түс: {"kontrast":1.08,"qanyq":1.15,"jyly":6,"aqqara":false}"""
        g = self.P.get("boyau")
        if not g: return fr
        np = self.np; x = fr.astype(np.float32); y = (x @ np.float32([.114, .587, .299]))[:, :, None]
        x = y + (x - y) * (0 if g.get("aqqara") else g.get("qanyq", 1)); x = (x - 120) * g.get("kontrast", 1) + 120 + np.float32([-g.get("jyly", 0), 0, g.get("jyly", 0)])
        return np.clip(x, 0, 255).astype(np.uint8)

    def dongelek(self, fr, clean, t, e):
        """ақ экран кезінде сөйлеп тұрған адам дөңгелек ішінде қалады"""
        np, cv, h = self.np, self.cv, self.geo.head(t); D = (300 if self.P["dongelek"] is True else int(self.P["dongelek"])) * K
        if not h: return fr
        a = min(M.ease((t - e["s"] - .25) / .25), M.ease((e["e"] - t - .3) / .2)); d = int(D * (.7 + .3 * a)) // 2 * 2
        if a <= .02: return fr
        c, q = (h[0] + h[2]) / 2 * K, (h[1] + h[3]) / 2 * K; r = min((h[3] - h[1]) * .72 * K, W * K / 2, H * K / 2)
        x0, y0 = int(M.clamp(c - r, 0, W * K - 2 * r)), int(M.clamp(q - r, 0, H * K - 2 * r)); im = cv.resize(clean[y0:y0 + int(2 * r), x0:x0 + int(2 * r)], (d, d), interpolation=cv.INTER_AREA)
        yy, xx = np.mgrid[0:d, 0:d].astype(np.float32); R = np.hypot(xx - d / 2 + .5, yy - d / 2 + .5); ring = np.clip(d / 2 - R, 0, 1); inn = np.clip(d / 2 - 9 * K - R, 0, 1)[:, :, None]
        im = im * inn + 255 * (1 - inn); X, Y = int(W / 2 * K - d / 2), int(self.P.get("dongelek_y", 1480) * K - d / 2); fr = fr.copy(); s = fr[Y:Y + d, X:X + d]; al = (ring * a)[:, :, None]; s[:] = (s * (1 - al) + im * al).astype(np.uint8)
        return fr


def cmd_sketch(a):
    P, (name, wd, info, geo) = resolve(a.video); T = {}
    for b in P["behind"]: T[(b["s"] + b["e"]) / 2] = "бастың артында"
    for e in P["screens"]:
        for q in (.45, max(.5, min(.93, 1 - .42 / (e["e"] - e["s"])))): T[e["s"] + (e["e"] - e["s"]) * q] = e["kind"]
    for e in P["badges"]: T[(e["s"] + e["e"]) / 2] = "белгі"
    for e in P["broll"]: T[(e["s"] + e["e"]) / 2] = "кадр"
    for c in P["chunks"]:
        t = max((c["words"] if "words" in c else c["lines"][-1]["words"])[-1]["s"] + (.12 if "words" in c else .32), c["s"] + .3); t = min(t, c["e"] - .15)
        if all(abs(t - x) > .35 for x in T): T[t] = "субтитр"
    ts = sorted(T); C, F = Comp(P, info, geo), []
    for i, t in enumerate(ts):
        s = M.grab(a.video, min(t, info["dur"] - .1), info); C.pa = None; F.append(C.frame(s, t))
    for i in range(0, len(F), 12): print("раскадровка: " + M.sheet(F[i:i + 12], ["%.1f с  %s" % (t, T[t]) for t in ts[i:i + 12]], os.path.join(M.DIRS["sketch"], "%s_раскадровка_%d.jpg" % (name, i // 12 + 1))))


# ------------------------------------------------------------ дыбыс
def auto_sfx(P):
    L = []; add = lambda t, k, d=-4: L.append({"t": round(max(0, t), 3), "sfx": k, "dB": d})
    for b in P["behind"]: add(b["s"], "vush", -5); add(b["s"], "bas", -5)
    for b in P["badges"]:
        add(b["s"], "pop")
        if b.get("to") is not None: [add(b["s"] + .08 * i, "sanaq") for i in range(9)]
    for x in P["broll"]: x["s"] > .3 and add(x["s"], "vush", -6)
    for e in P["screens"]:
        add(e["s"] + (.2 if e["trans"] == "baspaldaq" else 0), "uzyn_vush" if e["trans"] == "baspaldaq" else "vush", -4)
        if e.get("out") == "jogary": add(e["e"] - .15, "vush", -6)
        for i, t in enumerate(e["times"]):
            if e["kind"] == "salystyru" or (e["kind"] == "syilyq" and i == 0): [add(t + .1 + .07 * j, "sanaq") for j in range(11)]
            elif e["kind"] == "syilyq": add(t, "tyq"); add(t + .15, "sonar", -6)
            else: add(t, "pop" if e["kind"] in ("galereya", "jol") else "tyq")
    return L


def cmd_render(a):
    global K
    import numpy as np
    if a.k4: K = 2
    P, (name, wd, info, geo) = resolve(a.video); n = int(info["dur"] * FPS); step = 1
    if a.ulgi: n = min(n, int(a.sek * FPS))
    C = Comp(P, info, geo)
    s = max(geo.s0, min(1.0, geo.s0 * 1.1)) * K; sw, sh = int(info["W"] * s) // 2 * 2, int(info["H"] * s) // 2 * 2
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", a.video, "-vf", (M.hdr_chain() + "," if info["hdr"] else "") + "scale=%d:%d,fps=%d,format=bgr24" % (sw, sh, FPS), "-f", "rawvideo", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    tmp = os.path.join(wd, "by_video.mp4")
    enc = M.encoder(tmp, FPS, a.video if info["audio"] else None, (W * K, H * K), n / FPS, a.ulgi, 19)
    last = None
    for i in range(n):
        b = dec.stdout.read(sw * sh * 3)
        if len(b) == sw * sh * 3: last = np.frombuffer(b, np.uint8).reshape(sh, sw, 3)
        if last is None: M.die("видео оқылмады")
        enc.stdin.write(C.frame(last, i / FPS).tobytes())
        if i % 300 == 299: print("  %d/%d сек" % (i // FPS + 1, n // FPS), flush=True)
    dec.terminate(); enc.stdin.close()
    if enc.wait(): M.die("жазу сәтсіз")
    out = os.path.join(wd, "ulgi.mp4") if a.ulgi else M.next_version(name)
    if info["audio"]:
        import muzyka
        sfx = [dict(x, t=tm(x["t"], info["words"])) for x in P.get("sfx") or []] + (auto_sfx(P) if P.get("auto_sfx", True) else [])
        mu = P.get("music"); x, rep = muzyka.mix(tmp, {"music": dict({"below": 18, "lift": 3}, **mu) if mu else None, "sfx": sfx})
        # Reels қаттылығы: −14 LUFS, шыңын лимитер ұстайды
        g = 10 ** ((P.get("lufs", -14) - muzyka.lufs(x)) / 20); raw = (x * g).astype(np.float32)
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", tmp, "-f", "f32le", "-ar", str(muzyka.SR), "-ac", "2", "-i", "-", "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-af", "alimiter=limit=0.94:level=0:attack=3:release=60",
                            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out], input=raw.tobytes(), stderr=subprocess.PIPE)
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
    q = sp.add_parser("plan"); q.add_argument("video"); q.add_argument("--keep", action="store_true"); q.add_argument("--stil", help="стиль файлы, мысалы .claude/skills/neon/stil.json")
    sp.add_parser("raskadrovka").add_argument("video")
    q = sp.add_parser("render"); q.add_argument("video"); q.add_argument("--ulgi", action="store_true"); q.add_argument("--k4", action="store_true", help="2160x3840"); q.add_argument("--sek", type=float, default=20); q.add_argument("--max-mb", type=float, default=90)
    a = p.parse_args(); {"prep": cmd_prep, "plan": cmd_plan, "raskadrovka": cmd_sketch, "render": cmd_render}[a.c](a)


if __name__ == "__main__": main()
