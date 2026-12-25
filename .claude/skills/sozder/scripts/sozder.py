#!/usr/bin/env python3
"""Адамның сөйлегенін мәтінге айналдыру (қазақшаға күшейтілген). Файл ешқайда жіберілмейді.
  sozder.py setup
  sozder.py <видео/аудио> [--lang kk|ru|en] [--out мәтін.txt]
Қазақшада екі модель тыңдайды; келіспеген жері ⟨бірінші|екінші⟩ деп белгіленеді."""
import argparse, difflib, os, re, subprocess, sys
KK = [("Bushmangreen/faster-whisper-turbo-ksc2", 12), ("d1nagul00/kazakh-whisper-turbo-ct2", 9)]
OTHER = [("deepdml/faster-whisper-large-v3-turbo-ct2", 25)]
SR = 16000

def setup():
    try: import faster_whisper  # noqa
    except ImportError: subprocess.run([sys.executable, "-m", "pip", "install", "-q", "faster-whisper"], check=True)
    r = subprocess.run([sys.executable, "-c", "from faster_whisper import download_model as d\n"
                       f"for m in {[m for m, _ in KK + OTHER]!r}: d(m)"], stderr=subprocess.PIPE)
    if r.returncode:
        print("ЕСКЕРТУ: сөз танитын модель жүктелмеді (huggingface.co ашылмады). Орта баптауында желіні «Full» қыл да, жаңа чат баста.\n"
              "Оған дейін мәтінді пайдаланушыдан сұра: субтитр уақыты үзілістерге қарап жуық қойылады.")
        return False
    print("дайын"); return True

def cuts(y, mx):
    """Ең тыныш жерлерінен mx секундтан аспайтын бөліктерге бөлу (ұзын бөлікте модель сөйлем тастап кетеді)."""
    import numpy as np
    h = SR // 100
    e = np.sqrt(np.mean(y[:len(y) // h * h].reshape(-1, h) ** 2, axis=1))
    e = np.convolve(e, np.ones(15) / 15, "same")
    c = [0]
    while len(e) - c[-1] > mx * 100:
        a, b = c[-1] + mx * 40, c[-1] + mx * 100
        c.append(a + int(np.argmin(e[a:b])))
    return [x * h for x in c] + [len(y)]

def listen(y, name, mx, lang):
    from faster_whisper import WhisperModel
    m = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4)
    out, c = [], cuts(y, mx)
    for a, b in zip(c, c[1:]):
        if abs(y[a:b]).max() < 0.01: continue
        segs, _ = m.transcribe(y[a:b], language=lang, beam_size=5, without_timestamps=True,
                               condition_on_previous_text=False)
        ws = " ".join(s.text for s in segs).split()
        out += [(a / SR + (b - a) / SR * i / max(1, len(ws)), w) for i, w in enumerate(ws)]
    return out

def uaqyt(video, lang="kk"):
    """Әр сөздің уақыты [{"w","s","e"}]; модель не желі жоқ болса None (онда уақыт үзілістерге қарап жуық қойылады)"""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", video, "-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
                         stdout=subprocess.PIPE, check=True).stdout
    y = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    name, mx = (KK if lang == "kk" else OTHER)[0]
    try:
        from faster_whisper import WhisperModel
        m = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4)
    except Exception as e:
        print("сөз танитын модель ашылмады (%s). Ортаның желісі «Full» ме, тексер." % type(e).__name__); return None
    c, out = cuts(y, mx), []
    for a, b in zip(c, c[1:]):
        if b - a < 1600 or abs(y[a:b]).max() < .01: continue
        for s in m.transcribe(y[a:b], language=lang, word_timestamps=True, condition_on_previous_text=False)[0]:
            for w in s.words or []:
                if w.word.strip():
                    st = max(w.start, w.end - .35 - .09 * len(w.word))   # кідіріс сөзге қосылып кетпесін
                    out.append({"w": w.word.strip(), "s": round(a / SR + st, 3), "e": round(a / SR + w.end, 3)})
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("file"); p.add_argument("--lang", default="kk"); p.add_argument("--out")
    a = p.parse_args()
    if a.file == "setup": return setup()
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", a.file, "-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
                         check=True, stdout=subprocess.PIPE).stdout
    y = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    if len(y) < SR // 2: sys.exit("дыбыс жоқ немесе тым қысқа")
    r = [listen(y, m, mx, a.lang) for m, mx in (KK if a.lang == "kk" else OTHER)]
    if len(r) == 1: items = r[0]
    else:
        n = lambda ws: [re.sub(r"\W", "", w.lower()) for _, w in ws]
        items = []
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, n(r[0]), n(r[1]), False).get_opcodes():
            if op == "equal": items += r[0][i1:i2]
            else:
                j = lambda ws: " ".join(w for _, w in ws) or "—"
                t = r[0][i1][0] if i1 < i2 else r[1][j1][0]
                items.append((t, f"⟨{j(r[0][i1:i2])}|{j(r[1][j1:j2])}⟩"))
    lines, last = [], -99
    for t, w in items:
        if t - last >= 6: lines.append(f"[{int(t) // 60}:{int(t) % 60:02d}]"); last = t
        lines[-1] += " " + w
    s = "\n".join(lines)
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True); open(a.out, "w").write(s + "\n")
    print(s); print(f"\nкүмәнді жер: {s.count('⟨')}")

if __name__ == "__main__": main()
