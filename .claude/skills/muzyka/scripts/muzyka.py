#!/usr/bin/env python3
"""Дайын видеоға тегін музыка мен SFX қосу. Дауыс өзгермейді, бейне қайта кодталмайды.
  muzyka.py izde "guitar calm" [--n 6] [--cc0]      тегін музыка тізімі (нөмірлі)
  muzyka.py al N [N ...]                            таңдалғанын жүктеу -> .jumys/muzyka/
  muzyka.py tyndat VIDEO файл файл файл [--sek 14]  әр нұсқаны дауыспен бірге тыңдату -> Раскадровка/<аты>_музыка_N.mp4
  muzyka.py jospar VIDEO [--music ФАЙЛ] [--sfx-joq] -> .jumys/<аты>/dybys.json
  muzyka.py sal VIDEO                               -> Дайын/<аты>_дыбыс_vN.mp4 + өлшем"""
import argparse, json, os, re, subprocess, sys, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); SKILL = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(os.path.dirname(SKILL), "negiz", "scripts"))
import numpy as np
import negiz as M
SR, LIB = 48000, os.path.join(".jumys", "muzyka")
UA = "reels-shablon/1.0 (python)"
INC = "https://incompetech.com/music/royalty-free/"
# сөйлеп тұрған видеоға жарамайтын көңіл күйлер — іздеуші өзі сұрамаса, шығармаймыз
HEAVY = {"dark", "eerie", "unnerving", "aggressive", "intense", "suspenseful", "action", "mysterious", "humorous", "epic"}


# ------------------------------------------------------------ дыбыс құралдары
def read(p, ch=2, filt=None, ss=0, t=None):
    c = ["ffmpeg", "-v", "error", "-ss", str(ss)] + (["-t", str(t)] if t else []) + ["-i", p, "-vn", "-ac", str(ch), "-ar", str(SR)] + (["-af", filt] if filt else []) + ["-f", "f32le", "-"]
    r = subprocess.run(c, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if r.returncode or not r.stdout: M.die("дыбыс оқылмады: %s %s" % (p, r.stderr.decode()[-200:]))
    return np.frombuffer(r.stdout, np.float32).reshape(-1, ch).copy()


def lufs(x):
    """EBU R128 интегралды қаттылық"""
    if not len(x) or np.abs(x).max() < 1e-4: return -70.0
    r = subprocess.run(["ffmpeg", "-hide_banner", "-f", "f32le", "-ar", str(SR), "-ac", str(x.shape[1]), "-i", "-", "-af", "ebur128", "-f", "null", "-"],
                       input=x.astype(np.float32).tobytes(), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE).stderr.decode()
    return float(re.findall(r"I:\s+(-?[\d.]+|-inf) LUFS", r)[-1].replace("-inf", "-70"))


def db(x): return 10 ** (x / 20)
def env(x, ms):
    """жылжымалы RMS (10 мс қадам)"""
    h = SR // 100; n = len(x) // h
    p = (x[:n * h].mean(1) ** 2).reshape(n, h).mean(1); k = max(1, int(ms / 10))
    return np.sqrt(np.convolve(np.pad(p, k // 2, mode="edge"), np.ones(k) / k, "same")[k // 2:k // 2 + n] + 1e-12)
def up(e, n): return np.interp(np.arange(n) / SR * 100, np.arange(len(e)) + .5, e).astype(np.float32)[:, None]


def speech(v):
    """сөз бар жер 1, 0.45 с-тан ұзақ үзіліс 0 (10 мс қадам)"""
    e = 20 * np.log10(env(v, 50)); on = e > max(np.percentile(e, 95) - 28, -55)
    i, out = 0, on.copy()
    while i < len(on):
        j = i
        while j < len(on) and on[j] == on[i]: j += 1
        if not on[i] and j - i < 45: out[i:j] = True
        i = j
    return out


# ------------------------------------------------------------ SFX
def synth(kind, rng):
    t = lambda d: np.arange(int(d * SR)) / SR
    if kind == "tyq":     # жұмсақ шерту: ағаш тәрізді қысқа дыбыс
        x = t(.09); s = np.sin(2 * np.pi * 1850 * x) * np.exp(-x * 90) + .5 * np.sin(2 * np.pi * 3100 * x) * np.exp(-x * 160)
        return s + .25 * rng.standard_normal(len(x)) * np.exp(-x * 700)
    if kind == "sanaq":   # сан өскендегі ұсақ тықыл
        x = t(.03); return np.sin(2 * np.pi * 2400 * x) * np.exp(-x * 260) + .3 * rng.standard_normal(len(x)) * np.exp(-x * 900)
    if kind == "pop":
        x = t(.13); f = 380 + 620 * (1 - np.exp(-x * 45)); return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-x * 38) * np.minimum(1, x * 900)
    if kind == "sonar":   # сан тоқтағандағы жарқын қоңырау
        x = t(1.1); return sum(a * np.sin(2 * np.pi * f * x) * np.exp(-x * k) for f, a, k in ((1046.5, 1, 5), (1568, .6, 6), (2093, .35, 8), (3136, .15, 12))) * np.minimum(1, x * 400)
    if kind == "bas":     # төмен жұмсақ соққы
        x = t(.6); f = 48 + 60 * np.exp(-x * 22); return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-x * 7) * np.minimum(1, x * 500)
    M.die("мұндай SFX жоқ: " + kind)


FILES = {"vush": ["vush1", "vush2", "vush3"], "uzyn_vush": ["uzyn_vush"]}
# дауысқа қарағандағы шың деңгейі, dB (50 мс RMS)
LEVEL = {"vush": -11, "uzyn_vush": -12, "tyq": -11, "sanaq": -21, "pop": -11, "sonar": -13, "bas": -9}


def sfx_track(items, n, vref):
    rng = np.random.default_rng(3); out = np.zeros(n, np.float32); k = 0
    for it in items:
        kind = it["sfx"]
        if os.path.exists(kind): s = read(kind, 1)[:, 0]
        elif kind in FILES:
            s = read(os.path.join(SKILL, "sfx", FILES[kind][k % len(FILES[kind])] + ".wav"), 1)[:, 0]; k += 1
        else: s = synth(kind, rng).astype(np.float32)
        e = np.sqrt(np.convolve(s ** 2, np.ones(2400) / 2400, "same"))
        s = s * vref * db(LEVEL.get(kind, -11) + it.get("dB", 0)) / max(e.max(), 1e-6)
        f = min(len(s), 480); s[-f:] *= np.linspace(1, 0, f)
        # вуш шыңы дәл кадр ауысқан сәтке түседі, басқалары сол сәттен басталады
        a = int(it["t"] * SR) - (int(e.argmax()) if "vush" in kind else 0)
        b = max(0, a); s = s[b - a:][:max(0, n - b)]; out[b:b + len(s)] += s
    return out[:, None]


def auto_sfx(stem, dur):
    """наложение жоспарынан (nal.json) SFX; жоспар жоқ болса — бос"""
    p = os.path.join(".jumys", stem, "nal.json")
    if not os.path.exists(p): return []
    L = []; add = lambda t, k, **kw: L.append(dict(t=round(t, 3), sfx=k, **kw))
    for e in sorted(M.jload(p)["elements"], key=lambda e: e["s"]):
        s, d, k = e["s"], e["e"] - e["s"], e["kind"]
        if k in ("kadr", "jolaq") and s > .3: add(s, "vush", dB=-3)
        if k == "ekran": add(s + .1, "uzyn_vush")
        if k == "san":
            add(s + .25, "vush", dB=-2); t0, T = s + d * .42, d * .4      # nal.py-дағы санның өсу қисығы: 1-(1-x)^3
            last = -1
            for y in np.linspace(0, .97, 22):
                t = t0 + T * (1 - (1 - y) ** (1 / 3))
                if t - last >= .035: add(t, "sanaq"); last = t
            add(t0 + T * .9, "sonar")
        if k == "tizim":
            it = e["items"]; ts = e.get("times") or [s + d * (.12 + .6 * i / max(1, len(it) - 1)) for i in range(len(it))]
            for t in ts: add(t + .05, "tyq")
        if k == "belgi":
            for t in e.get("times") or [s + .15 + i * .35 for i in range(len(e["icons"]))]: add(t + .03, "pop")
    return [x for x in L if x["t"] < dur]


# ------------------------------------------------------------ музыка
def best_start(m, need):
    """әлсіз кіріспені өткізіп, музыка толық ойнай бастаған жерді табады"""
    e = 20 * np.log10(env(m, 1000)); med = np.median(e[e > e.max() - 30]); ok = np.where(e > med - 3)[0]
    a = ok[0] / 100 if len(ok) else 0
    return round(float(min(max(0, a - .3), max(0, len(m) / SR - need))), 2)


def music_track(path, n, start, spd, vl, below, lift):
    m = read(path, 2, "highpass=f=70,equalizer=f=2500:t=q:w=0.9:g=-3")    # сөздің анықтығына орын
    if start is None: start = best_start(m, n / SR)
    m = m[int(start * SR):]; x = SR
    if len(m) < 3 * SR: M.die("музыка тым қысқа")
    while len(m) < n:                                                     # қысқа болса, 1 секундтық өтумен қайталанады
        r = np.linspace(0, 1, x)[:, None]; b = m if len(m) < 8 * SR else m[:]
        m = np.concatenate([m[:-x], m[-x:] * np.sqrt(1 - r) + b[:x] * np.sqrt(r), b[x:]])
    m = m[:n].copy()
    e = 20 * np.log10(env(m, 3000)); m *= up(db(np.clip(np.median(e) - e, -6, 6) * .7), n)   # өз ішіндегі құлау/өрлеуді тегістеу
    g = np.where(spd, 0.0, lift).astype(np.float64)
    k = 35; g = np.convolve(np.pad(g, k, mode="edge"), np.hanning(2 * k + 1) / np.hanning(2 * k + 1).sum(), "valid")[:len(g)]
    sp = np.repeat(spd, SR // 100)[:n]; ref = m[:len(sp)][sp] if sp.any() else m
    m *= db(vl - below - lufs(ref)) * up(db(g), n)
    fi, fo = int(.12 * SR), min(n // 3, int(1.4 * SR))
    m[:fi] *= np.linspace(0, 1, fi)[:, None]; m[-fo:] *= (np.cos(np.linspace(0, np.pi, fo))[:, None] + 1) / 2
    return m, start


def mix(video, plan, dur=None):
    v = read(video, 2, t=dur); n = len(v); spd = speech(v); sp = np.repeat(spd, SR // 100)
    vl = lufs(v); vref = float(np.sqrt(np.mean(v[:len(sp)][sp].mean(1) ** 2))) if sp.any() else .1
    mu = plan.get("music"); m = np.zeros_like(v); st = None
    if mu:
        if not os.path.exists(mu["file"]): M.die("музыка файлы жоқ: " + mu["file"])
        m, st = music_track(mu["file"], n, mu.get("start"), spd, vl, mu.get("below", 14), mu.get("lift", 3))
    s = sfx_track(plan.get("sfx", []), n, vref); bed = m + s; out = v + bed
    # шың шегінен асса, ДАУЫСТЫ емес, тек фонды басамыз
    over = np.abs(out).max(1) > .97
    if over.any() and np.abs(v).max() <= .97:
        g = np.ones(n, np.float32)
        for i in np.unique(np.where(over)[0] // 480): g[max(0, (i - 1) * 480):(i + 2) * 480] = .3
        g = np.convolve(g, np.ones(480) / 480, "same")[:, None]; out = v + bed * g
    rep = {"дауыс_LUFS": round(vl, 1), "жалпы_LUFS": round(lufs(out), 1), "шың": round(float(np.abs(out).max()), 3)}
    if mu:
        q = m[:len(sp)][sp]; rep["музыка_дауыстан_төмен_dB"] = round(vl - lufs(q), 1); rep["музыка_басы_с"] = st
    if plan.get("sfx"):
        i = int(np.abs(s).argmax()); rep["sfx_саны"] = len(plan["sfx"]); rep["ең_қатты_sfx"] = "%.2f с, %.0f%% шың" % (i / SR, 100 * np.abs(s).max())
    return np.clip(out, -.999, .999), rep


def write(video, x, out, dur=None, goal=None):
    """goal: Reels қаттылығы (LUFS), шыңын лимитер ұстайды"""
    if goal is not None: x = x * db(max(-12.0, min(18.0, goal - lufs(x))))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    r = subprocess.run(["ffmpeg", "-v", "error", "-y"] + (["-t", str(dur)] if dur else []) + ["-i", video, "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-", "-map", "0:v", "-map", "1:a"] + (["-af", "alimiter=limit=0.94:level=0:attack=3:release=60"] if goal is not None else []) +
                       (["-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-vf", "scale=540:-2", "-pix_fmt", "yuv420p"] if dur else ["-c:v", "copy"]) +
                       ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out], input=x.astype(np.float32).tobytes(), stderr=subprocess.PIPE)
    if r.returncode: M.die(r.stderr.decode()[-300:])


# ------------------------------------------------------------ іздеу
def http(u):
    return urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=60).read()


def cached(name, u):
    os.makedirs(LIB, exist_ok=True); p = os.path.join(LIB, name)
    if not os.path.exists(p): open(p, "wb").write(http(u))
    return json.load(open(p))


def cmd_izde(a):
    W = re.findall(r"\w+", a.soz.lower()); res = []
    if not a.cc0:
        for p in cached("incompetech.json", INC + "pieces.json"):
            f = lambda k: (p.get(k) or "").lower()
            h, mm, s = (f("length") or "0:0:0").split(":"); d = int(h) * 3600 + int(mm) * 60 + int(s)
            feel = {x.strip() for x in f("feel").split(",")}
            if d < 45 or (feel & HEAVY) - set(W): continue
            sc = sum(3 * (w in f("feel")) + 3 * (w in f("instruments")) + (w in f("description")) for w in W) - .15 * f("instruments").count(",")
            if sum(any(w in f(k) for k in ("feel", "instruments", "description")) for w in W) < max(1, len(W) - 1): continue
            res.append((sc, {"title": p["title"], "by": "Kevin MacLeod (incompetech.com)", "lic": "CC BY 4.0", "url": INC + "mp3-royaltyfree/" + urllib.parse.quote(p["filename"]),
                             "dur": d, "info": "%s | %s | %s BPM" % (p.get("feel"), p.get("instruments"), p.get("bpm"))}))
    res = [r for _, r in sorted(res, key=lambda r: -r[0])[:a.n]]
    # FreePD қоры: тек сайттың өз бөлімдері (түпкі папкадағы бөтен файлдар алынбайды)
    cat = {"romantic": "calm soft love piano romantic", "upbeat": "upbeat happy bright fun energetic", "electronic": "electronic tech modern beat", "epic": "epic motivation cinematic",
           "scoring": "cinematic emotional calm", "world": "world ethnic folk", "comedy": "comedy funny humorous"}
    free = []
    for f in cached("freepd.json", "https://archive.org/metadata/freepd")["files"]:
        c, _, t = f["name"].partition("/")
        if c not in cat or not t.lower().endswith(".mp3") or float(f.get("length", 0) or 0) < 45: continue
        sc = sum(w in cat[c] for w in W) + 2 * sum(w in t.lower() for w in W)
        if sc: free.append((sc, {"title": t[:-4], "by": "FreePD", "lic": "CC0", "url": "https://archive.org/download/freepd/" + urllib.parse.quote(f["name"]), "dur": int(float(f["length"])), "info": "бөлімі: " + c}))
    res += [r for _, r in sorted(free, key=lambda r: -r[0])[:a.n]]
    if not res: M.die("табылмады — басқа ағылшын сөзбен ізде (calm, bright, uplifting, guitar, piano…)")
    M.jsave(os.path.join(LIB, "izde.json"), res)
    for i, r in enumerate(res): print("№%d  %s | %s | %d:%02d | %s" % (i + 1, r["title"], r["lic"], r["dur"] // 60, r["dur"] % 60, r["info"]))


def cmd_al(a):
    L = M.jload(os.path.join(LIB, "izde.json")); c = os.path.join(LIB, "avtorlar.json"); A = M.jload(c) if os.path.exists(c) else {}
    for n in a.n:
        if not 1 <= n <= len(L): M.die("мұндай нөмір жоқ: %d" % n)
        r = L[n - 1]; p = os.path.join(LIB, re.sub(r"\W+", "_", r["title"]).strip("_") + ".mp3")
        if not os.path.exists(p):
            open(p + ".part", "wb").write(http(r["url"])); read(p + ".part", 1, t=2); os.replace(p + ".part", p)
        A[p] = {k: r[k] for k in ("title", "by", "lic")}; print(p, "|", r["lic"], "| caption-ға автор керек" if r["lic"] != "CC0" else "| автор көрсету міндетті емес")
    M.jsave(c, A)


def stem_of(video):
    s = os.path.splitext(os.path.basename(video))[0]; s = re.sub(r"_v\d+$", "", s)
    return s, re.sub(r"_nal$", "", s)


def cmd_tyndat(a):
    s, src = stem_of(a.video)
    for i, f in enumerate(a.music):
        x, rep = mix(a.video, {"music": {"file": f}, "sfx": []}, a.sek)
        out = os.path.join(M.DIRS["sketch"], "%s_музыка_%d.mp4" % (s, i + 1)); write(a.video, x, out, a.sek); print(out, "|", os.path.basename(f), "|", rep)


def cmd_jospar(a):
    s, src = stem_of(a.video); info = M.probe(a.video); wd = os.path.join(".jumys", s); os.makedirs(wd, exist_ok=True)
    p = os.path.join(wd, "dybys.json"); sfx = [] if a.sfx_joq else auto_sfx(src, info["dur"])
    M.jsave(p, {"music": {"file": a.music, "start": a.start, "below": 14, "lift": 3} if a.music else None, "sfx": sfx})
    print("жоспар: %s — музыка: %s, SFX: %d" % (p, a.music or "жоқ", len(sfx)))
    if not sfx and not a.sfx_joq: print("наложение жоспары табылмады — SFX уақытын қолмен қос")
    for x in sfx:
        if x["sfx"] != "sanaq": print("  %.2f  %s" % (x["t"], x["sfx"]))


def cmd_sal(a):
    s, src = stem_of(a.video); p = os.path.join(".jumys", s, "dybys.json")
    if not os.path.exists(p): M.die("алдымен jospar")
    plan = M.jload(p); x, rep = mix(a.video, plan); out = M.next_version(s + "_дыбыс"); write(a.video, x, out, goal=plan.get("lufs", -14)); rep["қаттылық_LUFS"] = round(lufs(read(out)), 1)
    print(json.dumps(rep, ensure_ascii=False)); print("ДАЙЫН: " + out)
    c = os.path.join(LIB, "avtorlar.json"); r = (M.jload(c) if os.path.exists(c) else {}).get((plan.get("music") or {}).get("file"))
    if r and r["lic"] != "CC0": print('caption-ға қос: Music: "%s" by %s, %s' % (r["title"], r["by"], r["lic"]))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); sp = p.add_subparsers(dest="c", required=True)
    q = sp.add_parser("izde"); q.add_argument("soz"); q.add_argument("--n", type=int, default=6); q.add_argument("--cc0", action="store_true")
    sp.add_parser("al").add_argument("n", type=int, nargs="+")
    q = sp.add_parser("tyndat"); q.add_argument("video"); q.add_argument("music", nargs="+"); q.add_argument("--sek", type=float, default=14)
    q = sp.add_parser("jospar"); q.add_argument("video"); q.add_argument("--music"); q.add_argument("--start", type=float); q.add_argument("--sfx-joq", action="store_true")
    sp.add_parser("sal").add_argument("video")
    a = p.parse_args(); {"izde": cmd_izde, "al": cmd_al, "tyndat": cmd_tyndat, "jospar": cmd_jospar, "sal": cmd_sal}[a.c](a)


if __name__ == "__main__": main()
