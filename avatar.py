"""
Kanal avatari uchun real fotosuratlar: Pixabay'dan tungi/kayfiyatli suratlarni olib,
avatar uchun kvadrat qilib kesadi va egasiga Telegramda albom qilib yuboradi.
"""
import io
import json
import os
import random
import urllib.parse
import urllib.request
import uuid

from PIL import Image, ImageEnhance

QUERIES = ["crescent moon night sky", "street lamp night fog", "rain window night lights",
           "lonely person night city", "night sky stars silhouette", "moon clouds dark"]


def get(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "autopost"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def square(img_bytes, size=1024):
    im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    w, h = im.size
    s = min(w, h)
    im = im.crop(((w - s) // 2, (h - s) // 2, (w + s) // 2, (h + s) // 2)).resize((size, size), Image.LANCZOS)
    im = ImageEnhance.Brightness(im).enhance(0.92)
    out = io.BytesIO(); im.save(out, "JPEG", quality=92)
    return out.getvalue()


def collect(n=8):
    key = os.environ["PIXABAY_API_KEY"]
    picks = []
    for q in random.sample(QUERIES, len(QUERIES)):
        url = ("https://pixabay.com/api/?" + urllib.parse.urlencode({
            "key": key, "q": q, "image_type": "photo", "safesearch": "true",
            "order": "popular", "per_page": 20, "min_width": 1200}))
        from reel import is_real
        hits = [h for h in json.loads(get(url)).get("hits", []) if is_real(h)]
        random.shuffle(hits)
        for h in hits[:2]:
            try:
                picks.append((square(get(h["largeImageURL"])), h["pageURL"]))
            except Exception as e:
                print(f"O'tkazildi: {e}")
        if len(picks) >= n:
            break
    return picks[:n]


def send_album(photos):
    token, chat = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["ADMIN_CHAT_ID"]
    b = uuid.uuid4().hex
    media = [{"type": "photo", "media": f"attach://p{i}"} for i in range(len(photos))]
    media[0]["caption"] = "🖼 Kanal avatari uchun real suratlar (Pixabay, tekin litsenziya). Yoqqanini saqlab, kanalga qo'ying."
    body = f"--{b}\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n{chat}\r\n".encode()
    body += f"--{b}\r\nContent-Disposition: form-data; name=\"media\"\r\n\r\n{json.dumps(media)}\r\n".encode()
    for i, (data, _) in enumerate(photos):
        body += (f"--{b}\r\nContent-Disposition: form-data; name=\"p{i}\"; filename=\"p{i}.jpg\"\r\n"
                 "Content-Type: image/jpeg\r\n\r\n").encode() + data + b"\r\n"
    body += f"--{b}--\r\n".encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMediaGroup", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    with urllib.request.urlopen(req, timeout=180) as r:
        print(json.loads(r.read())["ok"])


if __name__ == "__main__":
    photos = collect()
    for _, src in photos:
        print("Manba:", src)
    send_album(photos)
