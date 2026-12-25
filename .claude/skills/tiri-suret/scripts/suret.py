#!/usr/bin/env python3
"""Мәтіннен тегін сурет салып, оны «тірі» кадрға айналдыру (осы ортада есептеледі, кредит кетпейді).
  suret.py setup                                       сессияда бір рет, 3–5 мин
  suret.py sal АТЫ "ағылшынша сипаттама" [--stil jyly] [--n 3] [--seed 1]   -> .jumys/suret/АТЫ_1.png …, АТЫ_barlyq.jpg
  suret.py qozgalt СУРЕТ.png [--sek 4] [--qimyl jaqyn] [--effekt bu:500,900 qar shan jaryq]  -> СУРЕТ.mp4 (1080x1920)
Эффект: bu:x,y (бу шығатын нүкте, 1080x1920-ға шаққанда) | qar | janbyr | shan | jaryq.  qar/janbyr тек алыс фонда көрінеді; :bari десе, бүкіл кадрда."""
import argparse, os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); SKILL = os.path.dirname(HERE)
VENV = os.path.expanduser("~/.cache/tiri-suret-venv"); PY = os.path.join(VENV, "bin", "python")
OUT = os.path.join(".jumys", "suret"); W, H, FPS = 1080, 1920, 30
STIL = {
    "jyly": ("warm cozy hand-drawn 2d animation film still, ", ", soft golden light, painterly gouache illustration"),
    "qiyal": ("surreal conceptual digital painting, ", ", dramatic warm light, dark background, highly detailed"),
    "juqa": ("minimal flat 2d illustration, ", ", simple shapes, muted warm colors, clean background"),
    "eskiz": ("loose pencil and ink sketch on cream paper, ", ", hand-drawn lines, light watercolor wash"),
    "joq": ("", "")}
NEG = "deformed hands, extra fingers, extra limbs, bad anatomy, blurry, text, letters, watermark, logo, frame, border, nude"


def die(m): print("ҚАТЕ: " + m); sys.exit(1)


def setup():
    if not os.path.exists(PY): subprocess.run([sys.executable, "-m", "venv", VENV], check=True)
    pip = [PY, "-m", "pip", "install", "-q", "--disable-pip-version-check"]
    subprocess.run(pip + ["torch", "torchvision", "--index-url", "https://download.pytorch.org/whl/cpu"], check=True)
    subprocess.run(pip + ["diffusers", "transformers", "accelerate", "safetensors", "opencv-python-headless", "pillow", "numpy"], check=True)
    subprocess.run([PY, os.path.abspath(__file__), "_models"], check=True)
    print("ДАЙЫН")


def pipe():
    import torch
    from diffusers import AutoPipelineForText2Image, LCMScheduler
    p = AutoPipelineForText2Image.from_pretrained("Lykon/dreamshaper-8-lcm", torch_dtype=torch.float32)
    p.scheduler = LCMScheduler.from_config(p.scheduler.config); p.set_progress_bar_config(disable=True)
    return p


def upscaler():
    """Real-ESRGAN general x4v3 (SRVGGNetCompact), BSD-3"""
    import torch, torch.nn as nn, torch.nn.functional as F
    from huggingface_hub import hf_hub_download
    f = hf_hub_download("clavidk/realesr-general-x4v3", "realesr-general-x4v3.pth")
    sd = torch.load(f, map_location="cpu", weights_only=True); sd = sd.get("params_ema") or sd.get("params") or sd

    class Net(nn.Module):
        def __init__(s):
            super().__init__(); L = [nn.Conv2d(3, 64, 3, 1, 1), nn.PReLU(64)]
            for _ in range(32): L += [nn.Conv2d(64, 64, 3, 1, 1), nn.PReLU(64)]
            s.body = nn.ModuleList(L + [nn.Conv2d(64, 48, 3, 1, 1)])

        def forward(s, x):
            o = x
            for l in s.body: o = l(o)
            return F.pixel_shuffle(o, 4) + F.interpolate(x, scale_factor=4, mode="nearest")
    n = Net(); n.load_state_dict(sd); return n.eval()


def depth_of(im):
    import torch, numpy as np
    from transformers import AutoImageProcessor, AutoModelForDepthEstimation
    I = "depth-anything/Depth-Anything-V2-Small-hf"
    p, m = AutoImageProcessor.from_pretrained(I), AutoModelForDepthEstimation.from_pretrained(I).eval()
    with torch.no_grad(): d = m(**p(images=im, return_tensors="pt")).predicted_depth[0].numpy()
    a, b = np.percentile(d, [1, 99]); return np.clip((d - a) / (b - a + 1e-6), 0, 1).astype(np.float32)   # 1 — жақын


def cmd_sal(a):
    import torch
    from PIL import Image, ImageDraw
    os.makedirs(OUT, exist_ok=True); p = pipe(); s0, s1 = STIL[a.stil]; q = s0 + a.sipat + s1
    if len(p.tokenizer(q).input_ids) > 77: print("ЕСКЕРТУ: сипаттама ұзын, соңы ескерілмейді — қысқарт")
    L = []
    for i in range(a.n):
        r = p(q, negative_prompt=NEG, num_inference_steps=7, guidance_scale=1.6, width=512, height=912, generator=torch.manual_seed(a.seed + i))
        f = os.path.join(OUT, "%s_%d.png" % (a.aty, i + 1))
        if (getattr(r, "nsfw_content_detected", None) or [False])[0]: print("№%d сүзгіден өтпеді — басқа seed" % (i + 1)); continue
        r.images[0].save(f); L.append(f); print(f, flush=True)
    if not L: die("сурет шықпады")
    sh = Image.new("RGB", (400 * len(L), 712)); d = ImageDraw.Draw(sh)
    for i, f in enumerate(L): sh.paste(Image.open(f).resize((400, 712)), (400 * i, 0)); d.rectangle([400 * i, 0, 400 * i + 46, 46], fill="black"); d.text((400 * i + 15, 8), os.path.splitext(f)[0][-1], fill="white", font_size=28)
    o = os.path.join(OUT, a.aty + "_barlyq.jpg"); sh.save(o, quality=88); print("суреттер: " + o)


def cmd_qozgalt(a):
    import cv2, numpy as np, torch
    from PIL import Image
    im = Image.open(a.suret).convert("RGB"); iw, ih = im.size
    r = W / H                                                    # 9:16-ға ортасынан қию
    if iw / ih > r: w = int(ih * r); im = im.crop(((iw - w) // 2, 0, (iw + w) // 2, ih))
    else: h = int(iw / r); im = im.crop((0, (ih - h) // 2, iw, (ih + h) // 2))
    D = depth_of(im)
    if im.width < 1000:
        x = torch.from_numpy(np.asarray(im, np.float32).transpose(2, 0, 1)[None] / 255)
        with torch.no_grad(): y = upscaler()(x)[0].clamp(0, 1).numpy().transpose(1, 2, 0)
        im = Image.fromarray((y * 255).astype(np.uint8))
    P = 1.10                                                     # қозғалысқа қор: шеті көрінбеуі үшін
    BW, BH = int(W * P), int(H * P)
    img = np.asarray(im.resize((BW, BH), Image.LANCZOS))[:, :, ::-1].copy()
    d = cv2.resize(D, (BW, BH), interpolation=cv2.INTER_CUBIC).clip(0, 1)
    # жақын заттың шеті созылмасын: тереңдікті сәл кеңейтіп, жұмсартамыз
    dw = cv2.GaussianBlur(cv2.dilate(d, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (19, 19))), (0, 0), 9)
    n = int(a.sek * FPS); yy, xx = np.mgrid[0:H, 0:W].astype(np.float32); rng = np.random.default_rng(4)
    fx = [e.split(":") for e in a.effekt]
    for e in fx:
        if e[0] not in ("bu", "qar", "janbyr", "shan", "jaryq"): die("мұндай эффект жоқ: " + e[0])
        if e[0] == "bu" and (len(e) < 2 or "," not in e[1]): die("бу үшін нүкте керек: bu:500,900")
    noise = []
    for s, v in ((44, 150), (20, 80)):                           # бу текстурасы: тігінен созылған талшықтар
        z = cv2.resize(rng.random((1400 // v + 2, 700 // s + 2)).astype(np.float32), (700, 1400), interpolation=cv2.INTER_CUBIC); noise.append(z)
    N = {"qar": 170, "janbyr": 260, "shan": 70}; pt = {k: rng.random((v, 5)).astype(np.float32) for k, v in N.items()}
    lum = cv2.GaussianBlur((img.max(2) > 200).astype(np.float32), (0, 0), 45)
    out = os.path.splitext(a.suret)[0] + ".mp4"
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", "%dx%d" % (W, H), "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
                            "-crf", "17", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    G = a.kush
    for i in range(n):
        t = i / FPS; u = i / max(1, n - 1); e = u * u * (3 - 2 * u) * .5 + u * .5
        zf, zb, px, py = 0., 0., 0., 0.
        if a.qimyl == "jaqyn": zf, zb, px = .075 * e, .025 * e, 14 * np.sin(u * np.pi - np.pi / 2)
        if a.qimyl == "alys": zf, zb, px = .075 * (1 - e), .025 * (1 - e), -14 * np.sin(u * np.pi - np.pi / 2)
        if a.qimyl == "ong": zf = zb = .02; px = 34 * (e * 2 - 1)
        if a.qimyl == "sol": zf = zb = .02; px = -34 * (e * 2 - 1)
        if a.qimyl == "joq": px = py = 0.
        py += 4 * np.sin(t * 1.3) * (a.qimyl != "joq")            # қолдағы камераның жеңіл тынысы
        # кері бейнелеу: шығыс нүктесінің тереңдігін екі итерациямен табамыз
        zf, zb, px, py = map(float, (zf, zb, px, py)); mx, my = xx + (BW - W) / 2, yy + (BH - H) / 2
        for _ in range(3):
            z = cv2.remap(dw, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            k = 1 / (1 + G * (zb + (zf - zb) * z)); s = G * (z - .5)
            mx = BW / 2 + (xx - W / 2) * k + px * s; my = BH / 2 + (yy - H / 2) * k + py * s
        fr = cv2.remap(img, mx, my, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
        zz = cv2.remap(d, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); f = fr.astype(np.float32)
        far = np.clip((a.alys_shek - zz) / .05, 0, 1)
        for x in fx:
            k = x[0]; everywhere = len(x) > 1 and x[1] == "bari"
            if k == "jaryq":
                g = .5 + .3 * np.sin(t * 5.1) + .2 * np.sin(t * 11.7 + 1); f += (cv2.remap(lum, mx, my, cv2.INTER_LINEAR) * 34 * g)[:, :, None] * np.float32([.45, .8, 1])
            if k == "bu":
                qx, qy = [float(v) * P for v in x[1].split(",")]; bw, bh = 340, 620     # нүкте камерамен бірге жүреді
                qz = float(dw[int(np.clip(qy, 0, BH - 1)), int(np.clip(qx, 0, BW - 1))]); ks, ss = 1 + G * (zb + (zf - zb) * qz), G * (qz - .5)
                cx, cy = (qx - BW / 2 - px * ss) * ks + W / 2, (qy - BH / 2 - py * ss) * ks + H / 2
                x0, y0 = int(cx - bw / 2), int(cy - bh); vy, vx = np.mgrid[0:bh, 0:bw].astype(np.float32); hgt = 1 - vy / bh
                sway = 26 * np.sin(hgt * 5 - t * 1.6) * hgt
                sx, sy = (vx + 200 - sway).astype(np.float32), (vy + 300 + t * 95).astype(np.float32)
                q = cv2.remap(noise[0], sx, sy % 1390, cv2.INTER_LINEAR) * .6 + cv2.remap(noise[1], sx, (sy + t * 45) % 1390, cv2.INTER_LINEAR) * .4
                wd = 34 + 66 * hgt; m = np.exp(-((vx - bw / 2 - sway) / wd) ** 2) * np.clip(hgt * 9, 0, 1) * np.clip(1 - hgt, 0, 1) ** 1.2 * np.clip((q - .24) * 2.0, 0, 1)
                a0, b0, a1, b1 = max(0, x0), max(0, y0), min(W, x0 + bw), min(H, y0 + bh)
                if a1 > a0 and b1 > b0:
                    m = cv2.GaussianBlur(m, (0, 0), 3)[b0 - y0:b1 - y0, a0 - x0:a1 - x0, None] * 1.15; m = np.minimum(m, .8); R = f[b0:b1, a0:a1]; f[b0:b1, a0:a1] = R + (np.float32([240, 246, 252]) - R) * m
            if k in pt:
                L = np.zeros((H, W), np.uint8)
                for c in pt[k]:
                    if k == "qar":
                        X = (c[0] * W + 28 * np.sin(t * (1 + c[2]) + c[3] * 6) + t * 18) % W; Y = (c[1] * H + t * (110 + 150 * c[2])) % H
                        cv2.circle(L, (int(X * 8), int(Y * 8)), int((1.6 + 3.8 * c[2]) * 8), int(110 + 130 * c[4]), -1, cv2.LINE_AA, 3)
                    if k == "janbyr":
                        X = (c[0] * W - t * 130) % W; Y = (c[1] * H + t * (1500 + 700 * c[2])) % H; cv2.line(L, (int(X), int(Y)), (int(X + 4), int(Y - 38 - 30 * c[2])), int(50 + 70 * c[4]), 1, cv2.LINE_AA)
                    if k == "shan":
                        X = (c[0] * W + 40 * np.sin(t * .5 + c[3] * 6)) % W; Y = (c[1] * H - t * (14 + 26 * c[2])) % H; b = .5 + .5 * np.sin(t * (1 + c[4] * 2) + c[3] * 9)
                        cv2.circle(L, (int(X * 8), int(Y * 8)), int((1.5 + 3 * c[2]) * 8), int(150 * b), -1, cv2.LINE_AA, 3)
                al = cv2.GaussianBlur(L, (0, 0), 1.4 if k != "janbyr" else .8).astype(np.float32) / 255
                if k != "shan" and not everywhere: al *= far
                al = al[:, :, None] * (.8 if k != "shan" else .6); f += (np.float32([200, 230, 255] if k == "shan" else [255, 252, 248]) - f) * al
        enc.stdin.write(f.clip(0, 255).astype(np.uint8).tobytes())
    enc.stdin.close()
    if enc.wait(): die("жазу сәтсіз")
    cv2.imwrite(os.path.splitext(a.suret)[0] + "_teren.jpg", (d * 255).astype(np.uint8)); print("ДАЙЫН: %s (%.1f с)" % (out, n / FPS))


def main():
    if sys.argv[1:] == ["setup"]: return setup()
    if sys.argv[1:] == ["_models"]:
        pipe(); upscaler(); from PIL import Image; depth_of(Image.new("RGB", (224, 392))); return
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); sp = p.add_subparsers(dest="c", required=True)
    q = sp.add_parser("sal"); q.add_argument("aty"); q.add_argument("sipat"); q.add_argument("--stil", choices=STIL, default="jyly"); q.add_argument("--n", type=int, default=3); q.add_argument("--seed", type=int, default=1)
    q = sp.add_parser("qozgalt"); q.add_argument("suret"); q.add_argument("--sek", type=float, default=4); q.add_argument("--qimyl", choices=["jaqyn", "alys", "ong", "sol", "joq"], default="jaqyn")
    q.add_argument("--kush", type=float, default=1.0); q.add_argument("--effekt", nargs="*", default=[])
    q.add_argument("--alys-shek", type=float, default=.14, help="қар/жаңбыр осыдан алыс жерде ғана көрінеді (0–1, *_teren.jpg-дағы қаралық)")
    a = p.parse_args()
    if os.path.realpath(sys.prefix) != os.path.realpath(VENV):
        if not os.path.exists(PY): die("алдымен: suret.py setup")
        os.execv(PY, [PY, os.path.abspath(__file__)] + sys.argv[1:])
    {"sal": cmd_sal, "qozgalt": cmd_qozgalt}[a.c](a)


if __name__ == "__main__": main()
