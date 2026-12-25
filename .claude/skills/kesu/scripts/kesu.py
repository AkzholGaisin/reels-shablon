#!/usr/bin/env python3
"""Паузаны, қайталанған және үзілген сөйлемдерді кесу. Бастапқы файл өзгермейді.
  kesu.py setup
  kesu.py tap  VIDEO [--lang kk]        сөзді таниды, кесу ұсынысын жасайды -> .jumys/<аты>/kesu.json
  kesu.py esep VIDEO [--pauza 0.25]     тізім: не қалады, не кесіледі
  kesu.py soz  VIDEO N                  N-фразадағы сөздердің уақыты (ішінен кесу үшін)
  kesu.py kes  VIDEO [--pauza 0.25] [--zoom 1.07]   -> Видео/<аты>_taza.mp4"""
import argparse, difflib, os, re, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [os.path.join(SK, d, "scripts") for d in ("negiz", "sozder")]
import negiz as M, sozder

FILL = re.compile(r"^(а+|э+|ә+|ы+|м+|у+|һм+|хм+|эм+|ам+|мхм)$")
FPS = M.FPS


def pcm(video, sr, ch):
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", video, "-vn", "-af", "aresample=async=1:first_pts=0", "-ac", str(ch),
                          "-ar", str(sr), "-f", "s16le", "-"], check=True, stdout=subprocess.PIPE).stdout
    return np.frombuffer(raw, np.int16).reshape(-1, ch).astype(np.float32) / 32768


def norm(t): return [re.sub(r"\W", "", w) for w in t.lower().split() if re.sub(r"\W", "", w)]


def retake(a, b):
    """a — b-ның сәтсіз айтылған нұсқасы ма (толық қайталау немесе жартысында үзілген)?"""
    A, B = norm(a), norm(b)
    if len(A) < 2 or len(B) < len(A) * .6: return False
    x = " ".join(A)
    best = max(difflib.SequenceMatcher(None, x, " ".join(B[:n]), False).ratio()
               for n in range(max(1, len(A) - 2), len(A) + 3))
    # басы бірдей болуы керек: ортасындағы ортақ сөз қайталау емес
    start = difflib.SequenceMatcher(None, " ".join(A[:2]), " ".join(B[:2]), False).ratio()
    return best >= .7 and start >= .75 or difflib.SequenceMatcher(None, x, " ".join(B), False).ratio() >= .85


def cmd_tap(a):
    from faster_whisper import WhisperModel
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    name, wd = M.workdir(a.video)
    info = M.probe(a.video)
    if not info["audio"]: M.die("видеода дыбыс жоқ")
    y = pcm(a.video, 16000, 1)[:, 0]
    runs = get_speech_timestamps(y, VadOptions(min_silence_duration_ms=280, speech_pad_ms=0, min_speech_duration_ms=120))
    if not runs: M.die("сөйлеген дауыс табылмады")
    # паузасыз ұзақ сөйлесе, ең тыныш жерлерінен ≤ 8 секундтық бөліктерге бөлеміз (екеуі де қалса, арасы кесілмейді)
    runs = [{"start": r["start"] + x, "end": r["start"] + z} for r in runs
            for c in [sozder.cuts(y[r["start"]:r["end"]], 8) if r["end"] - r["start"] > 9 * 16000 else [0, r["end"] - r["start"]]]
            for x, z in zip(c, c[1:]) if z - x > 1600]
    try: m = WhisperModel((sozder.KK if a.lang == "kk" else sozder.OTHER)[0][0], device="cpu", compute_type="int8",
                          cpu_threads=os.cpu_count() or 4)
    except Exception:
        m = None; print("ЕСКЕРТУ: сөз танитын модель жоқ (желі «Full» емес). Тек паузалар табылады, қайталауды мәтінге қарап өзің белгіле.")
    ph = []
    for k, r in enumerate(runs):   # әр үзікті бөлек тыңдаймыз: әйтпесе модель қайталауды өзі «жөндеп» жібереді
        s, e = r["start"] / 16000, r["end"] / 16000
        off = max(runs[k - 1]["end"] / 16000 if k else 0, s - .15)
        hi = runs[k + 1]["start"] / 16000 if k + 1 < len(runs) else len(y) / 16000
        seg = y[int(off * 16000):int(min(e + .15, hi) * 16000)]
        # сөз уақытын мұнда сұрамаймыз: онымен модель сөйлемнің соңына ойдан сөз қосады
        txt = "" if m is None else " ".join(g.text.strip() for g in m.transcribe(
            seg, language=a.lang, beam_size=5, temperature=0, without_timestamps=True, condition_on_previous_text=False,
            max_new_tokens=min(400, int(40 + (e - s) * 45)))[0])
        ph.append({"s": round(s, 3), "e": round(e, 3), "keep": True, "why": "", "text": txt, "drop": []})
    for i, p in enumerate(ph):
        w = norm(p["text"])
        if m is None: p.update(why="сөзі танылмады"); continue
        if not w or len(p["text"]) > 30 * (p["e"] - p["s"]) + 15:   # ұзақ болса, өзіміз кеспейміз — тыңдап шешу керек
            p.update(keep=p["e"] - p["s"] > .7, why="сөз анық танылмады, тексер")
        elif all(FILL.match(x) for x in w): p.update(keep=False, why="артық дыбыс")
        else:
            for j in range(i + 1, min(i + 6, len(ph))):
                if ph[j]["s"] - p["e"] < 25 and retake(p["text"], ph[j]["text"]):
                    p.update(keep=False, why="кейін қайта айтылған → %d" % (j + 1)); break
    M.jsave(os.path.join(wd, "kesu.json"), {"dur": info["dur"], "phrases": ph})
    cmd_esep(a)


def cmd_soz(a):
    """Бір фразаның ішіндегі сөздердің уақыты — ішінен сөз кесу үшін. Соңындағы артық сөздерді елеме."""
    from faster_whisper import WhisperModel
    p = M.jload(os.path.join(M.workdir(a.video)[1], "kesu.json"))["phrases"][a.n - 1]
    y = pcm(a.video, 16000, 1)[:, 0]
    off = max(0, p["s"] - .15)
    m = WhisperModel((sozder.KK if a.lang == "kk" else sozder.OTHER)[0][0], device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4)
    for g in m.transcribe(y[int(off * 16000):int((p["e"] + .15) * 16000)], language=a.lang, temperature=0, word_timestamps=True,
                          without_timestamps=True, max_new_tokens=min(400, int(20 + (p["e"] - p["s"]) * 30)))[0]:
        for w in g.words:
            if off + w.start < p["e"]: print("%.2f–%.2f  %s" % (off + w.start, off + w.end, w.word.strip()))


def pieces(d, pauza):
    """Қалатын аралықтар (кадрға дәл): [бастапқы кадр, соңғы кадр)"""
    out, n = [], int(d["dur"] * FPS)
    ph, pre, post = d["phrases"], pauza * .4, pauza * .6
    for i, p in enumerate(ph):
        if not p["keep"]: continue
        lo = ph[i - 1]["e"] if i else 0
        hi = ph[i + 1]["s"] if i + 1 < len(ph) else d["dur"]
        # көрші фразаның дыбысына кірмейміз
        spans = [[max(lo, p["s"] - pre), min(hi, p["e"] + post)]]
        for x, z in sorted(p.get("drop", [])):   # фраза ішіндегі артық сөздер, секундпен
            spans = [q for s, e in spans for q in ([s, min(e, x)], [max(s, z), e]) if q[1] - q[0] > .06]
        for s, e in spans:
            f0, f1 = max(0, round(s * FPS)), min(n, round(e * FPS))
            if out and (f0 <= out[-1][1] + 1): out[-1][1] = max(out[-1][1], f1)
            elif f1 > f0: out.append([f0, f1])
    return out


def cmd_esep(a):
    d = M.jload(os.path.join(M.workdir(a.video)[1], "kesu.json"))
    last = 0
    for i, p in enumerate(d["phrases"]):
        if p["s"] - last >= .5: print("          … пауза %.1f с" % (p["s"] - last))
        print("%s %2d  %5.1f–%5.1f  %s%s" % ("✅" if p["keep"] else "✂️", i + 1, p["s"], p["e"], p["text"] or "—",
              "   [%s]" % p["why"] if p["why"] else ""))
        for x, z in p.get("drop", []): print("          ✂️ ішінен %.2f–%.2f" % (x, z))
        last = p["e"]
    pc = pieces(d, a.pauza)
    k = sum(y - x for x, y in pc) / FPS
    print("бұрын %.1f с → кейін %.1f с (−%.1f с), кесу саны: %d" % (d["dur"], k, d["dur"] - k, max(0, len(pc) - 1)))


def cmd_kes(a):
    import cv2, numpy as np
    name, wd = M.workdir(a.video)
    d, info = M.jload(os.path.join(wd, "kesu.json")), M.probe(a.video)
    pc = pieces(d, a.pauza)
    if not pc: M.die("ештеңе қалмады")
    w, h = info["W"] // 2 * 2, info["H"] // 2 * 2
    fc = [f for f in M.analyze_faces(a.video, info) if f] if a.zoom > 1 else []
    cx, cy = (np.median([[(f[0] + f[2]) / 2, (f[1] + f[3]) / 2] for f in fc], 0) if fc else (w / 2, h * .42))
    # дыбыс: жапсарларда сыртыл шықпауы үшін 8 мс жұмсарту
    sr = 48000
    au, sp, seg, f = pcm(a.video, sr, 2), sr // FPS, [], int(sr * .008)
    r = np.linspace(0, 1, f, dtype=np.float32)[:, None]
    for x, y in pc:
        c = au[x * sp:y * sp]
        c = np.concatenate([c, np.zeros(((y - x) * sp - len(c), 2), np.float32)])
        c[:f] *= r; c[-f:] *= r[::-1]
        seg.append(c)
    wav = os.path.join(wd, "taza.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", "-", "-c:a", "pcm_s16le", wav],
                   input=np.concatenate(seg).tobytes(), check=True)
    vf = (M.hdr_chain() + "," if info["hdr"] else "") + "scale=%d:%d,fps=%d,format=bgr24" % (w, h, FPS)
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", a.video, "-vf", vf, "-f", "rawvideo", "-"],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    out = os.path.join(M.DIRS["src"], name + "_taza.mp4")
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", "%dx%d" % (w, h), "-r", str(FPS),
                            "-i", "-", "-i", wav, "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
                            "-pix_fmt", "yuv420p", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
                            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    i, k, last = 0, 0, None
    while k < len(pc):
        b = dec.stdout.read(w * h * 3)
        if len(b) == w * h * 3: last = b
        elif last is None: M.die("видео оқылмады")
        # видео ағыны дыбыстан сәл қысқа болса, соңғы кадрды ұстап тұрамыз
        if pc[k][0] <= i:
            fr = np.frombuffer(last, np.uint8).reshape(h, w, 3)
            if k % 2 and a.zoom > 1:   # кесілген жер секіріп көрінбеуі үшін әр екінші бөлік сәл жақын
                z = a.zoom
                fr = cv2.warpAffine(fr, np.float32([[z, 0, cx * (1 - z)], [0, z, cy * (1 - z)]]), (w, h), flags=cv2.INTER_LINEAR)
            enc.stdin.write(fr.tobytes())
        i += 1
        if i >= pc[k][1]: k += 1
    dec.terminate(); dec.stdout.close(); enc.stdin.close()
    if enc.wait(): M.die("жазу сәтсіз")
    o = M.probe(out)
    want = sum(y - x for x, y in pc) / FPS
    print("ДАЙЫН: %s  (%.1f с → %.1f с, %.1f МБ)%s" % (out, info["dur"], o["dur"], os.path.getsize(out) / 1e6,
          "" if abs(o["dur"] - want) < .12 else "  ЕСКЕРТУ: ұзақтығы күткеннен өзгеше"))


def main():
    if sys.argv[1:2] == ["setup"]:
        subprocess.run([sys.executable, M.__file__, "daiynda"], check=True)
        return sozder.setup()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", choices=["tap", "esep", "soz", "kes"]); p.add_argument("video"); p.add_argument("n", nargs="?", type=int, default=1)
    p.add_argument("--lang", default="kk"); p.add_argument("--pauza", type=float, default=.25); p.add_argument("--zoom", type=float, default=1.07)
    a = p.parse_args()
    {"tap": cmd_tap, "esep": cmd_esep, "soz": cmd_soz, "kes": cmd_kes}[a.cmd](a)


if __name__ == "__main__": main()
