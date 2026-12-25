#!/usr/bin/env python3
"""Үлгі видеоны зерттеп, оның стилін жаңа скиллге айналдыруға көмектеседі.
  uyren.py qara    ҮЛГІ.mp4                         өлшемдер мен суреттер -> .jumys/uyren/<аты>/
  uyren.py jaqyn   ҮЛГІ.mp4 --t 3.2 [--dur 1.2]     жазудың қалай шығатыны: кадр-кадрымен
  uyren.py tus     ҮЛГІ.mp4 --t 3.2 --jer 100,1200,980,1500     сол жердің дәл түстері (1080x1920 бойынша)
  uyren.py jana    АТЫ --sipat "қандай стиль, қашан қолданылады"   жаңа скилл папкасы: .claude/skills/<АТЫ>/
  uyren.py tekser  АТЫ                              скилл дұрыс құрылған ба
  uyren.py salystyr ҮЛГІ.mp4 НӘТИЖЕ.mp4             екеуін қатар қойған сурет пен сандар"""
import argparse, json, os, re, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); SK = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(SK, d, "scripts") for d in ("negiz", "muzyka")]
import negiz as M
import numpy as np
AT = 12                                    # кесуді іздегендегі кадр жиілігі


def small(info, w=108): return w, max(2, int(info["H"] * w / info["W"]) // 2 * 2)


def kesuler(video, info):
    """(кесу секундтары, жарқ еткен сәттер)"""
    import cv2
    prev, D, L = None, [], []
    for f in M.frames(video, info, small(info), AT):
        g = cv2.GaussianBlur(f, (5, 5), 0).astype(np.int16); L.append(float(g.mean())); D.append(0 if prev is None else float(np.abs(g - prev).mean())); prev = g
    D, L = np.array(D), np.array(L); cut = []
    for i in range(1, len(D)):
        a = np.r_[D[max(0, i - 6):i], D[i + 1:i + 7]]; base = np.median(a) if len(a) else 0
        if D[i] > 13 and D[i] > 3.2 * base + 5 and D[i] >= D[max(0, i - 2):i + 3].max(): cut.append(round(i / AT, 2))
    med = np.median(L); flash = [round(i / AT, 2) for i in range(1, len(L) - 1) if L[i] > med + 55 and L[i] >= L[i - 1] and L[i] > L[i + 1]]
    return cut, flash


def dybys(video, info, cut):
    import muzyka as Z
    if not info["audio"]: return {"дыбыс": "жоқ"}
    x = Z.read(video, 2); spd = Z.speech(x); e = 20 * np.log10(Z.env(x, 50)); r = {"жалпы_LUFS": round(Z.lufs(x), 1)}
    if spd.any() and (~spd).sum() > 30:
        d = float(np.median(e[spd]) - np.median(e[~spd])); r["үзілістегі_фон_дауыстан_төмен_dB"] = round(d, 1); r["фон_музыка"] = "бар сияқты" if d < 32 else "естілмейді"
    else:
        d = float(np.median(e) - np.percentile(e, 2)); r["ең_тыныш_сәт_дауыстан_төмен_dB"] = round(d, 1); r["фон_музыка"] = "бар сияқты, үзіліс жоқ: құлақпен тексертіп ал" if d < 26 else "естілмейді"
    h = Z.read(video, 1, "highpass=f=3500"); q = 20 * np.log10(Z.env(h, 40)); hit = [c for c in cut if len(q[int(c * 100) - 12:int(c * 100) + 12]) and q[max(0, int(c * 100) - 12):int(c * 100) + 12].max() > np.median(q) + 14]
    r["кесуде_дыбыс_эффектісі"] = "%d / %d кесуде дыбыс күшейеді" % (len(hit), len(cut)); return r


def turaqty(F):
    """бүкіл видеода бір орында тұратын жазу/логотип: шеті анық, бірақ өзгермейтін жер"""
    import cv2
    G = np.stack([cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in F]).astype(np.float32); sd = G.std(0); ed = np.stack([cv2.magnitude(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)) for g in G]).min(0)
    m = ((sd < 9) & (ed > 90)).astype(np.uint8); m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((9, 25))); n, _, S, _ = cv2.connectedComponentsWithStats(m); k = M.W / G.shape[2]
    return [[int(v * k) for v in (x, y, x + w, y + h)] for x, y, w, h, a in S[1:] if w * h > 500 and w > 30 and a > .3 * w * h][:4]


def tor(f):
    """үстіне координата торы салынған кадр: өлшемді көзбен дәл алу үшін"""
    from PIL import Image, ImageDraw
    im = Image.fromarray(f[:, :, ::-1].copy()); d = ImageDraw.Draw(im, "RGBA"); k = im.width / M.W
    for y in range(0, 1921, 160): d.line([0, y * k, im.width, y * k], fill=(255, 0, 90, 150), width=1); d.text((3, y * k + 1), str(y), font=M.font(15, 700), fill=(255, 0, 90, 255))
    for x in range(0, 1081, 180): d.line([x * k, 0, x * k, im.height], fill=(0, 190, 255, 130), width=1); d.text((x * k + 2, im.height - 20), str(x), font=M.font(15, 700), fill=(0, 190, 255, 255))
    return np.asarray(im)[:, :, ::-1]


def ekran(video, t, info, w=540):
    f = M.grab(video, min(t, info["dur"] - .08), info, (w, int(info["H"] * w / info["W"]) // 2 * 2)); return f


def cmd_qara(a):
    if not os.path.exists(a.video): M.die("файл жоқ: " + a.video)
    info = M.probe(a.video); nm = re.sub(r"\W+", "_", M.stem(a.video)); wd = os.path.join(M.JUMYS, "uyren", nm); os.makedirs(wd, exist_ok=True); d = info["dur"]
    cut, flash = kesuler(a.video, info); shots = np.diff([0] + cut + [d]); T = [d * (i + .5) / 24 for i in range(24)]; F = [ekran(a.video, t, info) for t in T]
    lab = lambda L: ["%.2f с" % t for t in L]; J = lambda n: os.path.join(wd, n)
    M.sheet(F, lab(T), J("1_жалпы.jpg"), col=8, w=230); B = [i * .25 for i in range(16) if i * .25 < d]; M.sheet([ekran(a.video, t, info) for t in B], lab(B), J("2_алғашқы_4_секунд.jpg"), col=8, w=230)
    if cut: C = [x for c in cut[:12] for x in (max(0, c - .1), c + .1)]; M.sheet([ekran(a.video, t, info) for t in C], lab(C), J("3_кесу_алды_арты.jpg"), col=8, w=230)
    # жазу ең көп өзгеретін 4 сәт — тормен, ірі
    pick = [T[i] for i in (2, 8, 14, 20)]; M.sheet([tor(ekran(a.video, t, info)) for t in pick], lab(pick), J("4_өлшеу_торы.jpg"), col=4, w=460)
    from_f = [f for f in F if f is not None]; P = turaqty([f for f in from_f]); r = {"өлшемі": "%dx%d" % (info["W"], info["H"]), "ұзақтығы": round(d, 1), "кадр_жиілігі": info["fps"], "кесу_саны": len(cut), "кесу_минутына": round(len(cut) / d * 60, 1),
        "орташа_план_с": round(float(shots.mean()), 2), "ең_қысқа_ұзын_план_с": [round(float(shots.min()), 2), round(float(shots.max()), 2)], "кесулер": cut, "жарқылдар": flash, "тұрақты_жазу_орны": P}
    r.update(dybys(a.video, info, cut)); face = [M.bet_tap(f) for f in from_f]; k = M.W / 540; on = [q[0] for q in face if q]
    if on: r["бет_бар_кадр_үлесі"] = "%d%%" % (100 * len(on) / len(face)); r["бет_ені_орташа"] = int(np.mean([q[2] - q[0] for q in on]) * k); r["иек_биіктігі"] = int(np.median([q[3] for q in on]) * k)
    M.jsave(J("өлшем.json"), r); print(json.dumps(r, ensure_ascii=False, indent=1)); print("СУРЕТТЕР (бәрін ашып қара): " + ", ".join(sorted(J(f) for f in os.listdir(wd) if f.endswith(".jpg"))))


def cmd_jaqyn(a):
    info = M.probe(a.video); wd = os.path.join(M.JUMYS, "uyren", re.sub(r"\W+", "_", M.stem(a.video))); T = [a.t + a.dur * i / 11 for i in range(12)]; T = [t for t in T if t < info["dur"]]
    print(M.sheet([ekran(a.video, t, info) for t in T], ["%.2f с" % t for t in T], os.path.join(wd, "жақын_%.1f.jpg" % a.t), col=6, w=300))


def cmd_tus(a):
    import cv2
    info = M.probe(a.video); f = M.grab(a.video, a.t, info); k = info["W"] / M.W; x0, y0, x1, y1 = [int(float(v) * k) for v in a.jer.split(",")]; q = f[y0:y1, x0:x1].reshape(-1, 3).astype(np.float32)
    if not len(q): M.die("--jer дұрыс емес: сол,төбе,оң,төмен")
    q = q[np.random.default_rng(0).permutation(len(q))[:20000]]; _, lb, c = cv2.kmeans(q, min(6, len(q)), None, (3, 30, .5), 3, cv2.KMEANS_PP_CENTERS); n = np.bincount(lb.ravel(), minlength=len(c))
    for i in np.argsort(-n): b, g, r = [int(round(v)) for v in c[i]]; print("#%02X%02X%02X  %d%%" % (r, g, b, 100 * n[i] / n.sum()))


STIL = {"aty": "", "font": "mont", "accent": "#FFE100", "vinetka": 0.2, "sub": {"tur": "qatar", "soz": 4, "px": 76, "qarip": "mont", "qalyn": 800, "bas": False, "tus": "#FFFFFF", "ekpin": "#FFE100", "kiru": "pop"}, "music": None, "lufs": -14}


def cmd_jana(a):
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,30}", a.aty): M.die("аты латынша, кіші әріппен болсын: мысалы aq-sary")
    d = os.path.join(SK, a.aty)
    if os.path.exists(d): M.die("мұндай скилл бар: " + a.aty)
    os.makedirs(d); s = open(os.path.join(os.path.dirname(HERE), "ulgi-skill.md"), encoding="utf-8").read(); open(os.path.join(d, "SKILL.md"), "w", encoding="utf-8").write(s.replace("{ATY}", a.aty).replace("{SIPAT}", a.sipat.replace("\n", " ")))
    M.jsave(os.path.join(d, "stil.json"), dict(STIL, aty=a.aty)); print("жасалды: %s\nенді SKILL.md мен stil.json-ды өлшемдерге қарап толтыр" % d)


KEYS = {"aty", "_", "font", "accent", "keypx", "vinetka", "sub", "music", "lufs", "sfx", "auto_sfx", "titul", "jolaq", "zoom_kesu", "base_zoom", "boyau", "ekran_fon", "dongelek", "dongelek_y", "broll", "screens", "badges", "pushes"}
SUB = {"tur", "soz", "arip", "px", "qarip", "qalyn", "bas", "kishi", "tus", "ekpin", "ekpin_fon", "ekpin_tus", "belgileu", "belgi_zoom", "birtindep", "fon", "fon_tur", "radius", "jiek", "jiek_px", "kolenke", "kiru", "al", "y", "x1", "lh", "jol"}


def cmd_tekser(a):
    d = os.path.join(SK, a.aty); bad = []; p = os.path.join(d, "SKILL.md")
    if not os.path.exists(p): M.die("SKILL.md жоқ: " + d)
    s = open(p, encoding="utf-8").read(); m = re.match(r"---\nname: (\S+)\ndescription: (.+)\n---\n", s)
    if not m: bad.append("SKILL.md басында name мен description дұрыс жазылмаған")
    elif m.group(1) != a.aty: bad.append("name папка атымен бірдей болсын")
    if re.search(r"\{[A-Z]+\}|ТОЛТЫР", s): bad.append("SKILL.md ішінде толтырылмаған жер бар")
    q = os.path.join(d, "stil.json")
    if os.path.exists(q):
        j = M.jload(q); bad += ["stil.json: белгісіз кілт «%s»" % k for k in j if k not in KEYS]; S = j.get("sub", {}); bad += ["sub: белгісіз кілт «%s»" % k for k in S if k not in SUB]
        if S and S.get("tur") not in ("blok", "qatar", "bir"): bad.append("sub.tur: blok, qatar не bir")
    elif not os.path.isdir(os.path.join(d, "scripts")): bad.append("stil.json да, scripts/ та жоқ")
    print("МӘСЕЛЕЛЕР:\n- " + "\n- ".join(bad) if bad else "СКИЛЛ ДҰРЫС: " + a.aty); sys.exit(1 if bad else 0)


def cmd_salystyr(a):
    I = [M.probe(v) for v in (a.ulgi, a.natije)]; F, L, R = [], [], []
    for v, i, n in zip((a.ulgi, a.natije), I, ("ҮЛГІ", "НӘТИЖЕ")):
        T = [i["dur"] * (k + .5) / 8 for k in range(8)]
        for t in T:
            f = ekran(v, t, i); h = f.shape[0]; F.append(f if h == 960 else np.pad(f, ((0, max(0, 960 - h)), (0, 0), (0, 0)))[:960]); L.append("%s  %.1f с" % (n, t))
        c, fl = kesuler(v, i); r = {"кесу_минутына": round(len(c) / i["dur"] * 60, 1), "орташа_план_с": round(i["dur"] / (len(c) + 1), 2), "жарқыл": len(fl)}; r.update(dybys(v, i, c)); R.append(r)
    for k in R[0]: print("%-36s үлгі: %-28s нәтиже: %s" % (k, R[0][k], R[1].get(k)))
    print("СУРЕТ: " + M.sheet(F, L, os.path.join(M.DIRS["sketch"], M.stem(a.natije) + "_салыстыру.jpg"), col=8, w=240))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest="c", required=True)
    s.add_parser("qara").add_argument("video"); q = s.add_parser("jaqyn"); q.add_argument("video"); q.add_argument("--t", type=float, required=True); q.add_argument("--dur", type=float, default=1.1)
    q = s.add_parser("tus"); q.add_argument("video"); q.add_argument("--t", type=float, required=True); q.add_argument("--jer", required=True)
    q = s.add_parser("jana"); q.add_argument("aty"); q.add_argument("--sipat", required=True); s.add_parser("tekser").add_argument("aty"); q = s.add_parser("salystyr"); q.add_argument("ulgi"); q.add_argument("natije")
    a = p.parse_args(); {"qara": cmd_qara, "jaqyn": cmd_jaqyn, "tus": cmd_tus, "jana": cmd_jana, "tekser": cmd_tekser, "salystyr": cmd_salystyr}[a.c](a)


if __name__ == "__main__": main()
