"""
G'amgin fon musiqasi sintezatori (mualliflik huquqisiz, har safar biroz boshqacha).
Sekin minor akkordlar, past pianino arpedjio, yumshoq pad va katta zal aks-sadosi.
"""
import random
import wave

import numpy as np

SR = 44100

PROGRESSIONS = {
    # nom: (akkordlar MIDI raqamlarida, bas notalari)
    "tun":     ([[57, 60, 64], [53, 57, 60], [50, 53, 57], [52, 56, 59]], [45, 41, 38, 40]),  # Am F Dm E
    "soginch": ([[50, 53, 57], [46, 50, 53], [43, 46, 50], [45, 49, 52]], [38, 34, 31, 33]),  # Dm Bb Gm A
    "yolgiz": ([[57, 60, 64], [52, 55, 59], [53, 57, 60], [55, 59, 62]], [45, 40, 41, 43]),  # Am Em F G
}


def hz(n):
    return 440.0 * 2 ** ((n - 69) / 12)


def piano(freq, dur, vel=1.0):
    t = np.arange(int(SR * dur)) / SR
    tone = np.zeros_like(t)
    for k, amp in enumerate([1.0, 0.45, 0.22, 0.12, 0.06], start=1):
        f = freq * k * (1 + 0.0004 * k * k)          # pianino torining ozgina noaniqligi
        tone += amp * np.sin(2 * np.pi * f * t) * np.exp(-t * (1.6 + 0.9 * k))
    attack = np.minimum(1, t / 0.008)
    return vel * tone * attack


def pad(freq, dur):
    t = np.arange(int(SR * dur)) / SR
    env = np.minimum(1, t / 1.2) * np.minimum(1, (dur - t) / 1.0).clip(0)
    s = sum(np.sin(2 * np.pi * freq * d * t) for d in (0.997, 1.0, 1.003)) / 3
    return 0.25 * s * env


def reverb(x, mix=0.45):
    """Schroeder uslubidagi aks-sado: 4 ta parallel comb filtr."""
    out = np.zeros(len(x) + SR * 3)
    src = np.concatenate([x, np.zeros(SR * 3)])
    for d_ms, g in [(29.7, 0.84), (37.1, 0.83), (41.1, 0.82), (43.7, 0.81)]:
        d = int(SR * d_ms / 1000)
        buf = src.copy()
        for i in range(d, len(buf), d):
            buf[i:i + d] += g * buf[i - d:i][: len(buf[i:i + d])]
        out += buf
    out /= 4
    wet = out[: len(src)]
    return (1 - mix) * src + mix * wet


def compose(seconds, style=None, seed=None):
    rng = random.Random(seed)
    style = style or rng.choice(list(PROGRESSIONS))
    chords, basses = PROGRESSIONS[style]
    total = int(SR * (seconds + 3))
    mix = np.zeros(total)
    bar = seconds / len(chords)
    beat = bar / 4

    def add(sig, at):
        i = int(at * SR)
        j = min(total, i + len(sig))
        mix[i:j] += sig[: j - i]

    for ci, (ch, bass) in enumerate(zip(chords, basses)):
        t0 = ci * bar
        add(0.55 * piano(hz(bass - 12), bar + 2.5, 0.9), t0)           # chuqur bas
        add(0.35 * piano(hz(bass), bar + 2.5, 0.7), t0)
        for n in ch:                                                    # pad
            add(pad(hz(n), bar + 1.0), t0)
        pattern = [ch[0], ch[1], ch[2], ch[1]]                          # sekin arpedjio
        for k, n in enumerate(pattern):
            add(0.30 * piano(hz(n + 12), 3.0, rng.uniform(0.6, 0.85)), t0 + k * beat + rng.uniform(0, 0.03))
        if rng.random() < 0.7:                                          # siyrak yuqori ohang
            n = rng.choice(ch) + 24
            add(0.18 * piano(hz(n), 3.5, 0.7), t0 + bar * rng.choice([0.5, 0.75]))

    mix = reverb(mix[: int(SR * seconds) + SR], mix=0.5)[: int(SR * seconds)]
    t = np.arange(len(mix)) / SR
    mix *= np.minimum(1, t / 1.5) * np.minimum(1, (seconds - t) / 2.0).clip(0)
    mix /= max(1e-6, np.abs(mix).max()) / 0.7
    return mix, style


def write_wav(path, seconds, style=None, seed=None):
    mix, style = compose(seconds, style, seed)
    pcm = (mix * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
    return style


if __name__ == "__main__":
    import sys
    for name in PROGRESSIONS:
        write_wav(f"{sys.argv[1] if len(sys.argv) > 1 else '.'}/{name}.wav", 12, name, seed=3)
