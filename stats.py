"""
Kanal statistikasi va "o'rganish".

  python stats.py          - kanal sahifasidan ko'rishlar/reaksiyalarni yig'adi,
                             mavzular reytingini topic_weights.json ga yozadi
  python stats.py report   - yuqoridagini qiladi va egasiga haftalik hisobot yuboradi

Ma'lumot manbai: https://t.me/s/<kanal> (ochiq veb-ko'rinish, kalit kerak emas).
"""
import html
import json
import os
import re
import sys
import time
import urllib.request
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).parent
WEIGHTS = ROOT / "topic_weights.json"
STATS = ROOT / "channel_stats.json"


def channel_name():
    return os.environ.get("TELEGRAM_CHANNEL", "@just_pathetic").lstrip("@").strip()


def parse_count(s):
    s = s.strip().replace(",", ".").upper()
    mult = 1
    if s.endswith("K"):
        mult, s = 1_000, s[:-1]
    elif s.endswith("M"):
        mult, s = 1_000_000, s[:-1]
    try:
        return int(float(s) * mult)
    except ValueError:
        return 0


def strip_tags(s):
    s = re.sub(r"<br\s*/?>", "\n", s)
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def parse_page(page):
    """t.me/s sahifasidan postlar ro'yxati."""
    posts = []
    blocks = re.split(r'(?=<div class="tgme_widget_message_wrap)', page)
    for b in blocks:
        m = re.search(r'data-post="[^/"]+/(\d+)"', b)
        if not m or "service_message" in b:      # "Channel created" kabi xizmat xabarlari
            continue
        pid = int(m.group(1))
        views = re.search(r'class="tgme_widget_message_views">([^<]+)<', b)
        text = re.search(r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', b, re.S)
        when = re.search(r'<time[^>]+datetime="([^"]+)"', b)
        reacts = sum(parse_count(x) for x in re.findall(r'class="tgme_reaction[^"]*".*?</i>\s*([\d.,]+[KM]?)', b, re.S))
        is_video = "tgme_widget_message_video" in b or "tgme_widget_message_roundvideo" in b
        posts.append({
            "id": pid,
            "views": parse_count(views.group(1)) if views else 0,
            "reactions": reacts,
            "text": strip_tags(text.group(1)) if text else "",
            "date": when.group(1) if when else "",
            "video": is_video,
        })
    return posts


def fetch_posts(pages=4):
    name = channel_name()
    url = f"https://t.me/s/{name}"
    seen, out = set(), []
    for _ in range(pages):
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            page = r.read().decode("utf-8", "replace")
        posts = [p for p in parse_page(page) if p["id"] not in seen]
        if not posts:
            break
        for p in posts:
            seen.add(p["id"])
        out += posts
        url = f"https://t.me/s/{name}?before={min(p['id'] for p in posts)}"
        time.sleep(1)
    return sorted(out, key=lambda p: p["id"])


SERVICE_RE = re.compile(r"^(channel (created|photo|name|title|description)|.*(pinned|joined|changed the channel))", re.I)
HUMAN_MAX_ID = int(os.environ.get("HUMAN_MAX_ID", "278"))   # bot ishga tushishidan oldingi postlar (odam yozgan)
STYLE = ROOT / "style_examples.json"


def build_style_examples(force=False):
    """Kanaldagi eski, odam yozgan postlardan uslub namunalari to'plami."""
    if STYLE.exists() and not force:
        return
    posts = fetch_posts(pages=20)
    good = []
    for p in posts:
        t = p["text"].strip()
        if p["id"] > HUMAN_MAX_ID or not (15 <= len(t) <= 400) or SERVICE_RE.match(t):
            continue
        if re.search(r"https?://|t\.me/|@\w|reklama|promo|aksiya|chegirma|kod", t, re.I):
            continue   # reklama va havolalarni olmaymiz
        good.append({"text": t, "views": p.get("views", 0), "reactions": p.get("reactions", 0)})
    if good:
        STYLE.write_text(json.dumps(good, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Uslub namunalari: {len(good)} ta")


def score(p, median_views):
    # ko'rishlar + reaksiyalar (reaksiya kuchliroq signal), eski postlar ham adolatli bo'lishi uchun mediana bilan normallashtiriladi
    return (p["views"] + 15 * p["reactions"]) / max(1, median_views)


def analyze():
    from bot import load_history, TOPICS
    posts = fetch_posts()
    hist = load_history()
    by_msg = {h.get("msg_id"): h for h in hist if h.get("msg_id")}
    by_text = {h["text"].strip(): h for h in hist}
    views_sorted = sorted(p["views"] for p in posts if p["views"]) or [1]
    median = views_sorted[len(views_sorted) // 2]

    topic_scores = defaultdict(list)
    for p in posts:
        h = by_msg.get(p["id"]) or by_text.get(p["text"].strip())
        p["topic"] = h.get("topic") if h else None
        p["score"] = round(score(p, median), 2)
        if p["topic"]:
            topic_scores[p["topic"]].append(p["score"])

    # har bir mavzu uchun og'irlik: o'rtacha natija, kam ma'lumot bo'lsa 1.0 ga yaqin (izlanish uchun)
    weights = {}
    for t in TOPICS:
        sc = topic_scores.get(t, [])
        n = len(sc)
        avg = sum(sc) / n if n else 1.0
        weights[t] = round((avg * n + 1.0 * 3) / (n + 3), 3)   # 3 ta "virtual" o'rtacha post bilan silliqlash
    WEIGHTS.write_text(json.dumps(weights, ensure_ascii=False, indent=1), encoding="utf-8")
    STATS.write_text(json.dumps({"updated": int(time.time()), "median_views": median, "posts": posts[-120:]},
                                ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(posts)} ta post tahlil qilindi, mediana {median} ko'rish")
    return posts, weights, median


def report():
    posts, weights, median = analyze()
    week_ago = time.time() - 7 * 86400
    recent = [p for p in posts if p["date"] and time.mktime(time.strptime(p["date"][:19], "%Y-%m-%dT%H:%M:%S")) >= week_ago] or posts[-30:]
    top = sorted(recent, key=lambda p: p["score"], reverse=True)[:5]
    vids = [p for p in recent if p["video"]]
    texts = [p for p in recent if not p["video"]]
    avg = lambda xs: round(sum(x["views"] for x in xs) / len(xs)) if xs else 0
    known = {p["topic"] for p in posts if p.get("topic")}
    ranked = sorted(((t, w) for t, w in weights.items() if t in known), key=lambda kv: kv[1], reverse=True)
    best_topics = ranked[:3]
    worst_topics = ranked[-2:] if len(ranked) >= 5 else []

    lines = ["📊 Haftalik hisobot", ""]
    lines.append(f"Postlar: {len(recent)} ta | o'rtacha ko'rish: {avg(recent)}")
    lines.append(f"🎬 Videolar: {avg(vids)} ko'rish | 📝 Matnlar: {avg(texts)} ko'rish")
    lines.append("")
    lines.append("🏆 Eng yaxshi postlar:")
    for i, p in enumerate(top, 1):
        kind = "🎬" if p["video"] else "📝"
        snippet = (p["text"][:60] + "…") if len(p["text"]) > 60 else (p["text"] or "(video)")
        lines.append(f"{i}. {kind} {p['views']} 👁 {p['reactions']} ❤️ — {snippet}")
    lines.append("")
    if best_topics:
        lines.append("🔥 Eng yaxshi mavzular: " + ", ".join(t for t, _ in best_topics))
    else:
        lines.append("🔥 Mavzular bo'yicha hali ma'lumot kam, bir necha kundan keyin aniqlashadi.")
    if worst_topics:
        lines.append("🧊 Kamroq yoqqanlar: " + ", ".join(t for t, _ in worst_topics))
    lines.append("")
    lines.append("Bot keyingi haftada yaxshi mavzularda ko'proq yozadi.")
    text = "\n".join(lines)
    print(text)

    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    admin = os.environ.get("ADMIN_CHAT_ID")
    if token and admin:
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=json.dumps({"chat_id": int(admin), "text": text}).encode(),
            headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=30).read()


if __name__ == "__main__":
    try:
        build_style_examples(force=sys.argv[1:] == ["style"])
    except Exception as e:
        print(f"Uslub namunalari yig'ilmadi: {e}")
    if sys.argv[1:] != ["style"]:
        report() if sys.argv[1:] == ["report"] else analyze()
