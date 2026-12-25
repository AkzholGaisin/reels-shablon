#!/usr/bin/env python3
"""Видеоның дыбысын «тыңдау»: дауысты музыкадан бөледі, музыканың көңіл күйін,
темпін, дыбыс эффектілерін табады. Файл ешқайда жіберілмейді.
  tynda.py setup | tynda.py <видео/аудио> [--json out.json]"""
import json, os, subprocess, sys, tempfile
VENV = os.path.expanduser("~/.cache/tynda-venv")
PY = VENV + "/bin/python"
CLAP, AST = "laion/clap-htsat-unfused", "MIT/ast-finetuned-audioset-10-10-0.4593"

def setup():
    subprocess.run([sys.executable, "-m", "venv", "--system-site-packages", VENV], check=True)
    subprocess.run([PY, "-m", "pip", "install", "-q", "librosa", "demucs-infer", "transformers"], check=True)
    subprocess.run([PY, "-c", "from huggingface_hub import snapshot_download as s\n"
        f"for m in ('{CLAP}','{AST}'): s(m, allow_patterns=['*.json','*.txt','*.safetensors'])"], check=True)
    print("дайын")

MOOD = ["calm emotional piano music", "sad melancholic music", "inspiring uplifting cinematic music",
        "dark tense suspense music", "energetic electronic dance music", "hip hop trap beat",
        "lo-fi chill beat", "ambient atmospheric pad drone", "acoustic guitar music",
        "orchestral strings music", "happy cheerful pop music", "phonk music with heavy bass"]
SFX = ["whoosh transition", "mouse click", "pop sound", "camera shutter", "deep bass boom impact",
       "riser", "notification ding", "keyboard typing", "glitch sound", "paper rustle", "cash register", "silence or steady music only"]

def main(path, out=None):
    import numpy as np, librosa, torch
    from transformers import pipeline
    torch.set_num_threads(os.cpu_count() or 2)
    tmp = tempfile.mkdtemp(prefix="tynda_")
    wav = tmp + "/a.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", path, "-vn", "-ac", "2", "-ar", "44100", wav], check=True)
    subprocess.run([sys.executable, "-m", "demucs_infer", "--two-stems", "vocals", "-o", tmp + "/sep", wav],
                   check=True, stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    voc, _ = librosa.load(tmp + "/sep/htdemucs/a/vocals.wav", sr=48000)
    bg, sr = librosa.load(tmp + "/sep/htdemucs/a/no_vocals.wav", sr=48000)
    db = lambda x: round(float(20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-9)), 1)
    dur = len(bg) / sr
    r = {"ұзақтығы": round(dur, 1), "дауыс_dB": db(voc), "фон_dB": db(bg)}
    r["фон_5с_сайын_dB"] = [db(bg[i:i + 5 * sr]) for i in range(0, len(bg), 5 * sr)]
    y = librosa.resample(bg, orig_sr=sr, target_sr=22050)
    r["темп_BPM_жуық"] = round(float(np.atleast_1d(librosa.beat.beat_track(y=y, sr=22050)[0])[0]))
    bg16 = librosa.resample(bg, orig_sr=sr, target_sr=16000)
    H, P = librosa.effects.hpss(y)
    r["соқпалы_үлесі"] = round(float(np.sum(P ** 2) / (np.sum(P ** 2) + np.sum(H ** 2) + 1e-9)), 2)
    clap = pipeline("zero-shot-audio-classification", model=CLAP)
    ast = pipeline("audio-classification", model=AST)
    top = lambda res, n: [(d["label"], round(d["score"], 2)) for d in res[:n]]
    r["музыка"] = [{"сек": f"{i}-{min(i + 10, int(dur))}",
                    "көңіл_күй": top(clap(bg[i * sr:(i + 10) * sr], candidate_labels=MOOD, hypothesis_template="{}"), 3),
                    "дыбыс_түрі": top(ast(bg16[i * 16000:(i + 10) * 16000]), 5)}
                   for i in range(0, max(1, int(dur) - 2), 10)]
    # эффектілер: фондағы кенет күшейген сәттер
    env = librosa.onset.onset_strength(y=y, sr=22050, hop_length=512)
    pk = librosa.util.peak_pick(env, pre_max=20, post_max=20, pre_avg=40, post_avg=40,
                                delta=float(np.std(env) * 2), wait=20)
    pk = sorted(sorted(pk, key=lambda i: -env[i])[:25])
    r["эффектілер"] = []
    for i in pk:
        t = i * 512 / 22050
        seg = bg[int(max(0, t - .4) * sr):int((t + .8) * sr)]
        r["эффектілер"].append({"сек": round(t, 2), "күші": round(float(env[i] / (np.std(env) + 1e-9)), 1),
            "болжам": top(clap(seg, candidate_labels=SFX, hypothesis_template="{}"), 2)})
    s = json.dumps(r, ensure_ascii=False, indent=1)
    if out: open(out, "w").write(s)
    for k, v in r.items():
        print(k + ":", *(["\n  " + json.dumps(x, ensure_ascii=False) for x in v] if isinstance(v, list) and v and isinstance(v[0], dict) else [v]))

if __name__ == "__main__":
    a = sys.argv[1:]
    if not a: sys.exit(__doc__)
    if a[0] == "setup": setup()
    elif os.path.realpath(sys.prefix) != os.path.realpath(VENV):
        if not os.path.exists(PY): sys.exit("алдымен: tynda.py setup")
        os.execv(PY, [PY, __file__] + a)
    else: main(a[0], a[a.index("--json") + 1] if "--json" in a else None)
