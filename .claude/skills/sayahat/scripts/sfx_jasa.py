#!/usr/bin/env python3
"""Мем дыбыстарын синтездейді -> ../sfx/*.wav (бір рет жасалған, қайта іске қосу керек емес)."""
import os, numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt
SR = 48000; OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sfx")
R = np.random.default_rng(7)
T = lambda d: np.arange(int(d * SR)) / SR
osc = lambda f: np.sin(2 * np.pi * np.cumsum(f) / SR)
def bp(x, a, b): return sosfilt(butter(2, [a, b], "band", fs=SR, output="sos"), x)
def lp(x, a): return sosfilt(butter(2, a, "low", fs=SR, output="sos"), x)
def put(n, *parts):
    y = np.zeros(int(n * SR))
    for t, s in parts:
        i = int(t * SR); s = s[:len(y) - i]; y[i:i + len(s)] += s
    return y
def bell(fs, d, k): t = T(d); return sum(a * np.sin(2 * np.pi * f * t) * np.exp(-t * k * (1 + i * .4)) for i, (f, a) in enumerate(fs))
def brass(f, d, wah=5.5, slide=0.):
    t = T(d); fr = f * (1 + .012 * np.sin(2 * np.pi * wah * t) * np.minimum(1, t * 3)) * 2 ** (-slide * (t / d) ** 2 / 12)
    ph = 2 * np.pi * np.cumsum(fr) / SR; w = .55 + .45 * np.sin(2 * np.pi * wah * t - 1.2)
    y = sum(np.sin(k * ph) / k ** (1.0 + .8 * (1 - w)) for k in range(1, 14))
    return y * np.minimum(1, t * 25) * np.minimum(1, (d - t) * 14)

def make():
    t = T(.62); n = R.standard_normal(len(t)); mv = np.abs(np.sin(2 * np.pi * (1.6 * t + 2.4 * t ** 2)))
    c = np.zeros(len(t)); 
    for a, b in ((350, 1.0), (900, .8), (2100, .55)): c += b * bp(n, a, a * 1.9)
    yield "scratch", (c * mv * 1.4 + .5 * osc(200 + 1500 * mv) * mv * bp(n, 200, 4000)) * np.minimum(1, (.62 - t) * 20)
    t = T(.9); f = 420 * np.maximum(.03, 1 - t / .9) ** 1.6
    yield "stop", lp(sum(osc(f * k) / k for k in (1, 1.5, 2, 3, 4)) + .15 * R.standard_normal(len(t)), 2600) * np.minimum(1, (.9 - t) * 6)
    yield "trombon", put(2.9, (0, brass(311, .42)), (.46, brass(294, .42)), (.92, brass(277, .42)), (1.38, brass(262, 1.45, 5, 1.2)))
    k = lambda f0: (lambda t: osc(f0 * (1 + 1.2 * np.exp(-t * 35))) * np.exp(-t * 14) + .25 * bp(R.standard_normal(len(t)), 1500, 6000) * np.exp(-t * 40))(T(.4))
    t = T(1.4); cr = sosfilt(butter(2, 5000, "high", fs=SR, output="sos"), R.standard_normal(len(t))) * np.exp(-t * 4)
    yield "badum", put(1.9, (0, k(190)), (.17, k(140)), (.46, k(60) + 0), (.46, cr * .9))
    t = T(.07); m = bp(R.standard_normal(len(t)), 1800, 7000) * np.exp(-t * 45)
    yield "kassa", put(1.5, (0, m), (.08, m * 1.2), (.17, bell([(2093, 1), (4186, .5), (5274, .35)], 1.3, 5)), (.25, bell([(2637, 1), (5274, .5), (6272, .3)], 1.2, 5)))
    t = T(.65); yield "qate", lp(np.sign(np.sin(2 * np.pi * 118 * t)) + np.sign(np.sin(2 * np.pi * 125 * t)), 1500) * np.minimum(1, t * 80) * np.minimum(1, (.65 - t) * 30)
    yield "durys", put(1.0, (0, bell([(1318, 1), (2637, .3)], .9, 6)), (.11, bell([(1976, 1), (3951, .3)], .88, 5)))
    t = T(1.8); yield "bum", np.tanh(2.2 * (osc(42 + 70 * np.exp(-t * 16)) * np.exp(-t * 2.4) + .35 * lp(R.standard_normal(len(t)), 500) * np.exp(-t * 12)))
    t = T(1.6); x = t / 1.6; yield "osu", (bp(R.standard_normal(len(t)), 600, 7000) * x ** 2.5 + .45 * osc(180 + 1100 * x ** 2) * x ** 2) * np.minimum(1, (1.6 - t) * 60)
    c = lambda d, a: a * bp(R.standard_normal(int(d * SR)), 1500, 9000) * np.exp(-T(d) * 95)
    yield "foto", put(.32, (0, c(.1, 1)), (.075, c(.12, .8)), (.02, .35 * osc(np.full(int(.2 * SR), 210.)) * np.exp(-T(.2) * 45)))
    h = lambda f: osc(f * (1 + np.exp(-T(.25) * 30))) * np.exp(-T(.25) * 16)
    yield "jurek", put(1.8, (0, h(52)), (.24, .75 * h(46)), (.92, h(52)), (1.16, .75 * h(46)))
    t = T(.35); yield "flash", bp(R.standard_normal(len(t)), 2500, 12000) * np.exp(-t * 14) * np.minimum(1, t * 200) + .3 * osc(3200 * np.exp(-t * 4)) * np.exp(-t * 16)
    # hook жазуының дыбысы: қысқа соққы + терең 2,4 с гүріл + биік жылтыр үндер (үлгідегідей құрылым)
    t = T(2.4); e = np.exp(-t * 1.1) * np.minimum(1, t * 30) * (.8 + .2 * np.sin(2 * np.pi * 1.1 * t + 1))
    sub = np.tanh(1.8 * osc(44 + 26 * np.exp(-t * 9))) * e; hit = np.exp(-t * 55) * R.standard_normal(len(t)); shine = bell([(1568, .5), (3136, .35), (4699, .5), (6272, .3)], 2.4, 1.6)
    yield "hook", (sub + .55 * hit + .13 * shine) * np.minimum(1, (2.4 - t) * 4)
    yield "qonyrau", bell([(2349, 1), (4699, .55), (7040, .3)], 1.1, 5)

if __name__ == "__main__":
    for name, y in make():
        y = y / np.abs(y).max() * .89; f = 240; y[-f:] *= np.linspace(1, 0, f)
        wavfile.write(os.path.join(OUT, name + ".wav"), SR, (y * 32767).astype(np.int16)); print(name, round(len(y) / SR, 2))
