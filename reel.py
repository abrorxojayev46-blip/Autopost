"""
Iqtibosdan 1080x1920 Reels video yasaydi.

  fon    : Pexels'dan tungi/kayfiyatli vertikal video (PEXELS_API_KEY bo'lsa),
           bo'lmasa o'zimiz chizgan tungi fon (bokeh chiroqlar)
  matn   : ekran o'rtasida oq iqtibos, pastda watermark
  musiqa : assets/music/*.mp3 bo'lsa o'shandan, bo'lmasa o'zimiz sintez qilgan
           sokin pianino-pad (mualliflik huquqi muammosiz)

Ishlatish:  python reel.py "iqtibos matni" out.mp4
"""
import json
import math
import os
import random
import re
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).parent
W, H = 1080, 1920
FONTS = [  # (fayl, o'lcham koeffitsienti) - har safar tasodifiy tanlanadi
    (ROOT / "assets" / "CrimsonText-SemiBoldItalic.ttf", 1.18),
    (ROOT / "assets" / "Cardo-Italic.ttf", 1.10),
]
FONT_WM = ROOT / "assets" / "Inter-Regular.otf"
WATERMARK = os.environ.get("WATERMARK", "@just_pathetic")

SCENES = [  # raqobatchi kanallardagi kabi kayfiyatli, real sahnalar (Pixabay qidiruv so'zlari)
    "rain window night", "night city street lights", "car driving night city", "street lamp night",
    "man walking alone night", "night sky moon clouds", "dark clouds sunset", "city skyline night",
    "snow falling night street", "night highway driving", "apartment windows night", "empty street night",
    "hand holding cup coffee", "train window night", "ocean waves night", "candle flame dark",
]
MOOD_TAGS = ("night", "dark", "rain", "evening", "light", "lights", "lonely", "alone", "street", "window",
             "moon", "sunset", "dusk", "city", "snow", "fog", "car", "road", "clouds", "candle", "coffee", "lamp")


def scene_for(text):
    """Gemini iqtibosni o'qib, unga eng mos sahnani tanlaydi. Ishlamasa - tasodifiy."""
    key = os.environ.get("GEMINI_API_KEY")
    if key and text:
        try:
            from bot import http_json
            listing = "\n".join(f"{i}. {s}" for i, s in enumerate(SCENES))
            prompt = (f"Iqtibos: {text}\n\nBu iqtibos uchun Instagram Reels fon videosi tanlash kerak. "
                      f"Kayfiyati va mazmuniga eng mos sahna raqamini tanla. Faqat bitta raqam yoz.\n{listing}")
            model = os.environ.get("GEMINI_MODEL", "gemini-flash-latest")
            out = http_json(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}",
                            {"contents": [{"parts": [{"text": prompt}]}],
                             "generationConfig": {"temperature": 0.3, "maxOutputTokens": 200,
                                                  "thinkingConfig": {"thinkingBudget": 0}}})
            parts = out.get("candidates", [{}])[0].get("content", {}).get("parts", [])
            m = re.search(r"\d+", parts[0].get("text", "")) if parts else None
            if m and int(m.group()) < len(SCENES):
                print(f"AI tanlagan sahna: {SCENES[int(m.group())]}")
                return SCENES[int(m.group())]
        except Exception as e:
            print(f"Sahna tanlanmadi: {e}")
    return random.choice(SCENES)


def mean_luma(path: Path) -> float:
    """Videoning o'rtasidagi kadr yorug'ligi (0-255)."""
    try:
        out = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", "2", "-i", str(path), "-frames:v", "1",
                              "-vf", "scale=64:-1,format=gray", "-f", "rawvideo", "-"],
                             capture_output=True, check=True, timeout=60).stdout
        return sum(out) / max(1, len(out))
    except Exception:
        return 0.0


PEXELS_QUERIES = [
    "night city lights", "rain window night", "street lights night",
    "dark clouds sky", "city night apartment", "night road car lights",
    "snow night street", "dark sunset clouds", "night traffic bokeh",
]


# ---------------------------------------------------------------- fon video
def pexels_video(dest: Path) -> bool:
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        return False
    q = urllib.parse.quote(random.choice(PEXELS_QUERIES))
    url = f"https://api.pexels.com/videos/search?query={q}&orientation=portrait&per_page=40"
    req = urllib.request.Request(url, headers={"Authorization": key, "User-Agent": "autopost"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read())
        videos = [v for v in data.get("videos", []) if v.get("duration", 0) >= 6]
        random.shuffle(videos)
        for v in videos:
            files = [f for f in v["video_files"]
                     if f.get("height") and f.get("width") and f["height"] > f["width"]
                     and 1280 <= f["height"] <= 2560]
            if not files:
                continue
            best = min(files, key=lambda f: abs(f["height"] - 1920))
            req2 = urllib.request.Request(best["link"], headers={"User-Agent": "autopost"})
            with urllib.request.urlopen(req2, timeout=120) as r, open(dest, "wb") as f:
                f.write(r.read())
            print(f"Pexels fon: {v.get('url')}")
            return True
    except Exception as e:  # tarmoq xatosi bo'lsa zaxira fonga o'tamiz
        print(f"Pexels ishlamadi: {e}")
    return False


def synthetic_background(dest_png: Path):
    """Qorong'i ko'k-binafsha osmon + xira shahar chiroqlari (bokeh)."""
    rng = np.random.default_rng()
    y = np.linspace(0, 1, H)[:, None]
    top = np.array([8, 10, 22]); bottom = np.array([26, 18, 34])
    grad = (top + (bottom - top) * y[..., None]).repeat(W, axis=1).astype(np.uint8)
    img = Image.fromarray(grad, "RGB")
    glow = Image.new("RGB", (W // 4, H // 4), (0, 0, 0))
    d = ImageDraw.Draw(glow)
    palette = [(255, 196, 120), (255, 170, 90), (255, 230, 180), (140, 170, 255), (255, 120, 120)]
    for _ in range(70):
        x = rng.integers(0, W // 4); yy = rng.integers(H // 8, H // 4)
        r = int(rng.integers(3, 12)); c = palette[rng.integers(0, len(palette))]
        a = rng.uniform(0.25, 0.8)
        d.ellipse([x - r, yy - r, x + r, yy + r], fill=tuple(int(v * a) for v in c))
    glow = glow.filter(ImageFilter.GaussianBlur(4)).resize((W, H), Image.BICUBIC)
    img = Image.fromarray(np.clip(np.asarray(img, np.int16) + np.asarray(glow, np.int16), 0, 255).astype(np.uint8))
    img.save(dest_png)


FAKE_TAGS = ("ai generated", "ai-generated", "generated", "ai art", "artificial intelligence", "midjourney",
             "stable diffusion", "render", "3d", "cgi", "animation", "animated", "cartoon", "illustration",
             "digital art", "fantasy", "loop", "motion graphics", "abstract")


def is_real(hit) -> bool:
    """Faqat kamerada olingan haqiqiy kadrlar: AI/3D/animatsiya teglari bo'lsa rad etamiz."""
    tags = (hit.get("tags") or "").lower()
    return not any(t in tags for t in FAKE_TAGS) and not hit.get("isAiGenerated")


def pixabay_video(dest: Path, scene: str = None) -> bool:
    key = os.environ.get("PIXABAY_API_KEY")
    if not key:
        return False
    scene = scene or random.choice(SCENES)
    url = (f"https://pixabay.com/api/videos/?key={key}&q={urllib.parse.quote(scene)}&video_type=film"
           f"&safesearch=true&per_page=50&order=relevance")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "autopost"})
        with urllib.request.urlopen(req, timeout=30) as r:
            hits = [h for h in json.loads(r.read()).get("hits", [])
                    if h.get("duration", 0) >= 6 and is_real(h)
                    and any(t in (h.get("tags") or "").lower() for t in MOOD_TAGS)]
        top = hits[:15]                                  # eng mos 15 tadan tasodifiy (har safar boshqacha)
        random.shuffle(top)
        for h in top[:5]:
            vids = [v for v in h.get("videos", {}).values() if v.get("url") and v.get("height", 0) >= 1080]
            if not vids:
                continue
            best = min(vids, key=lambda v: v["height"])
            req2 = urllib.request.Request(best["url"], headers={"User-Agent": "autopost"})
            with urllib.request.urlopen(req2, timeout=180) as r, open(dest, "wb") as f:
                f.write(r.read())
            luma = mean_luma(dest)
            if luma > 115:                               # juda yorug'/kunduzgi - kayfiyatga to'g'ri kelmaydi
                print(f"Juda yorug' ({luma:.0f}), boshqasi: {h.get('pageURL')}")
                continue
            print(f"Pixabay fon [{scene}] yorug'lik {luma:.0f}: {h.get('pageURL')}")
            return True
    except Exception as e:
        print(f"Pixabay ishlamadi: {e}")
    return False


def own_clip(dest: Path) -> bool:
    """assets/backgrounds/ ichiga o'zingiz yuklagan tungi videolar (eng yaxshisi)."""
    folder = ROOT / "assets" / "backgrounds"
    clips = sorted(folder.glob("*.mp4")) + sorted(folder.glob("*.mov")) if folder.exists() else []
    if not clips:
        return False
    src = random.choice(clips)
    dest.write_bytes(src.read_bytes())
    print(f"O'z videongiz: {src.name}")
    return True


def background_video(dest: Path, text: str = "") -> bool:
    if random.random() < 0.5 and own_clip(dest):        # o'z videolaringiz bo'lsa, yarim holatda ulardan
        return True
    scene = scene_for(text)
    return pixabay_video(dest, scene) or pixabay_video(dest, scene) or own_clip(dest) or pexels_video(dest)


# ---------------------------------------------------------------- matn qatlami
def wrap(text, font, max_w, draw):
    lines = []
    for para in text.split("\n"):
        words, cur = para.split(), ""
        for w in words:
            t = (cur + " " + w).strip()
            if draw.textlength(t, font=font) <= max_w:
                cur = t
            else:
                if cur:
                    lines.append(cur)
                cur = w
        lines.append(cur)
    return lines


EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]+")


def text_overlay(text: str, dest: Path):
    text = re.sub(r"[ \t]+", " ", EMOJI_RE.sub("", text)).strip()   # shriftda emoji yo'q
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    font_path, k = random.choice(FONTS)
    size = int((52 if len(text) < 120 else 44 if len(text) < 260 else 38) * k)
    font = ImageFont.truetype(str(font_path), size)
    lines = wrap(text, font, 820, d)
    lh = int(size * 1.32)
    y0 = int(H * 0.42) - (len(lines) * lh) // 2

    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    for i, ln in enumerate(lines):
        x = (W - d.textlength(ln, font=font)) / 2
        sd.text((x, y0 + i * lh + 3), ln, font=font, fill=(0, 0, 0, 200))
        d.text((x, y0 + i * lh), ln, font=font, fill=(255, 255, 255, 255))
    shadow = shadow.filter(ImageFilter.GaussianBlur(6))

    wm_font = ImageFont.truetype(str(FONT_WM), 32)
    wx = (W - d.textlength(WATERMARK, font=wm_font)) / 2
    d.text((wx, int(H * 0.80)), WATERMARK, font=wm_font, fill=(255, 255, 255, 190))
    Image.alpha_composite(shadow, layer).save(dest)


# ---------------------------------------------------------------- musiqa
def synth_music(dest: Path, seconds: float, sr=44100):
    """Sekin, g'amgin akkordlar: Am - F - C - G (pianino + pad)."""
    t = np.arange(int(sr * seconds)) / sr
    out = np.zeros_like(t)
    note = lambda n: 440.0 * 2 ** ((n - 69) / 12)
    chords = [[57, 60, 64], [53, 57, 60], [48, 52, 55], [55, 59, 62]]
    random.shuffle(chords[1:])
    step = seconds / len(chords)
    for ci, ch in enumerate(chords):
        start = ci * step
        seg = (t >= start) & (t < start + step + 1.5)
        tt = t[seg] - start
        for n in ch:
            f = note(n)
            pad = 0.10 * np.sin(2 * np.pi * f * tt) * (1 - np.exp(-tt * 1.5)) * np.exp(-tt * 0.25)
            pad += 0.05 * np.sin(2 * np.pi * f * 1.003 * tt) * (1 - np.exp(-tt))
            out[seg] += pad
        # pianino ohanglari
        mel = random.sample(ch, 2) + [ch[0] + 12]
        for k, n in enumerate(mel):
            ts = start + k * step / 3
            s2 = (t >= ts)
            tt = t[s2] - ts
            f = note(n + 12)
            out[s2] += 0.12 * np.exp(-tt * 2.2) * (np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(4 * np.pi * f * tt))
    # oddiy aks-sado
    d = int(sr * 0.32)
    for g in (0.35, 0.18):
        out[d:] += g * out[:-d]
        d *= 2
    out /= max(1e-6, np.abs(out).max()) / 0.6
    pcm = (out * 32767).astype(np.int16)
    with wave.open(str(dest), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(pcm.tobytes())


def track_duration(path: Path) -> float:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                              "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True)
        return float(out.stdout.strip())
    except Exception:
        return 0.0


def pick_music(tmp: Path, seconds: float):
    """(fayl, boshlanish soniyasi). assets/music/ dagi treklardan tasodifiy parcha kesiladi."""
    folder = ROOT / "assets" / "music"
    tracks = [p for ext in ("*.mp3", "*.m4a", "*.wav", "*.ogg") for p in folder.glob(ext)] if folder.exists() else []
    if tracks:
        track = random.choice(tracks)
        dur = track_duration(track)
        # boshidagi va oxiridagi 10% ni tashlab, eng "o'rta" qismidan kesamiz
        lo, hi = dur * 0.10, dur * 0.90 - seconds
        start = random.uniform(lo, hi) if hi > lo else 0.0
        print(f"Musiqa: {track.name} ({start:.0f}s dan)")
        return track, start
    p = tmp / "music.wav"
    from music import write_dark_wav
    style = write_dark_wav(p, seconds)
    print(f"Musiqa: sintez ({style})")
    return p, 0.0


# ---------------------------------------------------------------- yig'ish
def make_reel(text: str, out: Path):
    dur = max(7.0, min(13.0, 6.0 + len(text) / 22))
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        overlay = tmp / "text.png"
        text_overlay(text, overlay)
        silent = os.environ.get("SILENT_REEL") == "1"
        if silent:
            music, music_start = None, 0.0
        else:
            music, music_start = pick_music(tmp, dur)
        bg = tmp / "bg.mp4"
        if background_video(bg, text):
            bg_in = ["-stream_loop", "-1", "-i", str(bg)]
            bg_f = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                    "gblur=sigma=2.5,eq=brightness=-0.12:saturation=0.8,fps=30[bg]")
        elif os.environ.get("ALLOW_SYNTH_BG") != "1":
            raise RuntimeError("Fon video topilmadi (PIXABAY_API_KEY yo'q yoki ishlamadi)")
        else:
            png = tmp / "bg.png"
            synthetic_background(png)
            bg_in = ["-loop", "1", "-framerate", "30", "-i", str(png)]
            frames = int(dur * 30)
            bg_f = (f"[0:v]scale={int(W*1.15)}:-2,"
                    f"crop={W}:{H}:x='(in_w-{W})/2*(1-n/{frames})':y='(in_h-{H})/2',fps=30[bg]")
        fade_out = dur - 1.2
        fc = (f"{bg_f};[bg][1:v]overlay=0:0,fade=t=in:st=0:d=0.6,fade=t=out:st={fade_out}:d=1.2,format=yuv420p[v];"
              + (f"[2:a]anull[a]" if silent else f"[2:a]afade=t=in:st=0:d=1,afade=t=out:st={dur-1.5}:d=1.5[a]"))
        cmd = ["ffmpeg", "-y", "-loglevel", "error", *bg_in, "-i", str(overlay),
               *(["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"] if silent else
                 ["-ss", f"{music_start:.2f}", "-stream_loop", "-1", "-i", str(music)]),
               "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{dur:.2f}",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", "30",
               "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-movflags", "+faststart", str(out)]
        subprocess.run(cmd, check=True)
    print(f"Reel tayyor: {out} ({dur:.1f}s)")
    return out


if __name__ == "__main__":
    make_reel(sys.argv[1], Path(sys.argv[2] if len(sys.argv) > 2 else "reel.mp4"))
