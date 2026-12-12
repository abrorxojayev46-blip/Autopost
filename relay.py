"""
Instagram uchun "qoralama -> siz -> Instagram" zanjiri.

  python relay.py draft   - musiqasiz Reels yasab, sizga shaxsiy chatda yuboradi
  python relay.py inbox   - siz qaytargan videolarni olib, Instagram'ga joylaydi

Kerakli secretlar: TELEGRAM_BOT_TOKEN, ADMIN_CHAT_ID, GEMINI_API_KEY, PIXABAY_API_KEY, IG_ACCESS_TOKEN
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent
STATE = ROOT / "relay_state.json"
CHANNEL_LINK = os.environ.get("CHANNEL_LINK", "t.me/just_pathetic")
HASHTAGS = "#quotes #sadquotes #love #missingyou #deepthoughts #relatable #reels #explore"


def load_state():
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"offset": 0, "drafts": {}}


def save_state(s):
    # eski qoralamalarni tozalaymiz (oxirgi 60 tasi qoladi)
    d = s["drafts"]
    if len(d) > 60:
        s["drafts"] = dict(sorted(d.items(), key=lambda kv: kv[1]["ts"])[-60:])
    STATE.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")


def tg(method, params=None, files=None, timeout=60):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    url = f"https://api.telegram.org/bot{token}/{method}"
    if files:
        import uuid
        b = uuid.uuid4().hex
        body = b""
        for k, v in (params or {}).items():
            body += f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
        for k, path in files.items():
            body += (f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{Path(path).name}\"\r\n"
                     "Content-Type: video/mp4\r\n\r\n").encode() + Path(path).read_bytes() + b"\r\n"
        body += f"--{b}--\r\n".encode()
        req = urllib.request.Request(url, data=body, headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    else:
        req = urllib.request.Request(url, data=json.dumps(params or {}).encode(),
                                     headers={"Content-Type": "application/json"})
    import time as _t
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                res = json.loads(r.read().decode())
            break
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            if attempt == 4:
                raise
            print(f"Tarmoq uzildi ({e}), qayta urinaman...")
            _t.sleep(5 * (attempt + 1))
    if not res.get("ok"):
        raise RuntimeError(f"Telegram: {res}")
    return res["result"]


def admin():
    return int(os.environ["ADMIN_CHAT_ID"])


def make_caption(quote, english=None):
    text = english or quote
    return f"{text}\n\n📌 More on Telegram: {CHANNEL_LINK}\n\n{HASHTAGS}"


# ---------------------------------------------------------------- qoralama
def draft():
    import bot
    from reel import make_reel
    os.environ["SILENT_REEL"] = "1"
    history = bot.load_history()
    manual = os.environ.get("QUOTE", "").strip()
    from bank import take
    banked = None if manual else take()
    if manual:
        quote, topic = manual, "qo'lda"
    elif banked:
        quote, topic = banked, "kanal"
    else:
        quote, topic = bot.generate("short", history)
    out = ROOT / "out"; out.mkdir(exist_ok=True)
    video = make_reel(quote, out / "draft.mp4")
    msg = tg("sendVideo", {
        "chat_id": admin(), "supports_streaming": "true", "width": "1080", "height": "1920",
        "caption": "📸 INSTAGRAM UCHUN video\n\nMusiqa qo'shib Instagram'ga joylang, caption pastda 👇"
    }, files={"video": video}, timeout=180)
    # caption alohida xabar: bosib ushlab, "Copy" qilish oson bo'lsin
    try:
        english = bot.translate_en(quote)
    except Exception as e:
        print(f"Tarjima ishlamadi: {e}")
        english = None
    tg("sendMessage", {"chat_id": admin(), "text": make_caption(quote, english)})
    st = load_state()
    st["drafts"][str(msg["message_id"])] = {"quote": quote, "ts": int(time.time()), "posted": False}
    save_state(st)
    history.append({"text": quote, "kind": "igdraft", "topic": topic, "msg_id": msg["message_id"], "ts": int(time.time())})
    bot.save_history(history)
    print(f"Qoralama yuborildi: {quote}")


# ---------------------------------------------------------------- kiruvchi xabarlar
def download_file(file_id, dest):
    info = tg("getFile", {"file_id": file_id})
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    url = f"https://api.telegram.org/file/bot{token}/{info['file_path']}"
    with urllib.request.urlopen(url, timeout=180) as r:
        dest.write_bytes(r.read())
    return dest


def inbox():
    import ig
    st = load_state()
    updates = tg("getUpdates", {"offset": st["offset"] + 1 if st["offset"] else 0, "timeout": 0,
                                "allowed_updates": ["message"]})
    me = admin()
    for u in updates:
        st["offset"] = max(st["offset"], u["update_id"])
        m = u.get("message") or {}
        if m.get("chat", {}).get("id") != me:
            continue
        media = m.get("video") or (m.get("document") if str(m.get("document", {}).get("mime_type", "")).startswith("video") else None)
        if not media:
            if m.get("text", "").startswith("/start"):
                tg("sendMessage", {"chat_id": me, "reply_markup": {"remove_keyboard": True}, "text": "Salom! Men har kuni sizga Reels qoralamasini yuboraman. "
                                                         "Musiqa qo'shib, reply qilib qaytarsangiz, Instagram'ga joylayman."})
            continue
        if media.get("file_size", 0) > 20 * 1024 * 1024:
            tg("sendMessage", {"chat_id": me, "reply_to_message_id": m["message_id"],
                               "text": "⚠️ Video 20 MB dan katta, Telegram bot uni yuklab ololmaydi. Kichikroq qilib yuboring."})
            continue
        reply_id = str((m.get("reply_to_message") or {}).get("message_id", ""))
        d = st["drafts"].get(reply_id)
        if not d:  # reply qilinmagan bo'lsa, eng oxirgi joylanmagan qoralamani olamiz
            pending = [(k, v) for k, v in st["drafts"].items() if not v["posted"]]
            if pending:
                reply_id, d = max(pending, key=lambda kv: kv[1]["ts"])
        quote = (d or {}).get("quote") or (m.get("caption") or "").strip()
        path = download_file(media["file_id"], ROOT / "out" / f"in_{m['message_id']}.mp4")
        try:
            media_id = ig.publish_reel(path, make_caption(quote) if quote else f"📌 {CHANNEL_LINK}\n\n{HASHTAGS}")
            if d:
                d["posted"] = True
            tg("sendMessage", {"chat_id": me, "reply_to_message_id": m["message_id"],
                               "text": f"✅ Instagram'ga joylandi (id {media_id})"})
        except Exception as e:
            print(f"Xato: {e}")
            tg("sendMessage", {"chat_id": me, "reply_to_message_id": m["message_id"],
                               "text": f"❌ Joylanmadi: {str(e)[:300]}"})
        save_state(st)  # har bir videodan keyin holatni saqlaymiz
    save_state(st)


# ---------------------------------------------------------------- eski sozlamalarni tozalash
def cleanup():
    """Botdagi eski (ombor) sozlamalarni o'chiradi va yangilarini qo'yadi."""
    info = tg("getWebhookInfo")
    print(f"Eski webhook: {info.get('url') or 'yo`q'} | kutilayotgan xabarlar: {info.get('pending_update_count', 0)}")
    tg("deleteWebhook", {"drop_pending_updates": True})
    for scope in ({"type": "default"}, {"type": "all_private_chats"},
                  {"type": "all_group_chats"}, {"type": "all_chat_administrators"}):
        for lang in ("", "uz", "ru", "en"):
            params = {"scope": scope}
            if lang:
                params["language_code"] = lang
            tg("deleteMyCommands", params)
            tg("setMyDescription", {"description": "", **({"language_code": lang} if lang else {})}) if scope["type"] == "default" else None
            tg("setMyShortDescription", {"short_description": "", **({"language_code": lang} if lang else {})}) if scope["type"] == "default" else None
    tg("setChatMenuButton", {"menu_button": {"type": "default"}})
    try:
        tg("setChatMenuButton", {"chat_id": admin(), "menu_button": {"type": "default"}})
    except Exception:
        pass
    tg("setMyCommands", {"commands": [{"command": "start", "description": "Botni ishga tushirish"}]})
    tg("setMyDescription", {"description": f"Har kuni Reels qoralamalarini tayyorlaydi va Instagram'ga joylaydi. Kanal: {CHANNEL_LINK}"})
    tg("setMyShortDescription", {"short_description": f"Kanal: {CHANNEL_LINK}"})
    new_name = os.environ.get("NEW_BOT_NAME", "").strip()
    if new_name:
        tg("setMyName", {"name": new_name})
    me = tg("getMe")
    print(f"Tozalandi: @{me.get('username')} ({me.get('first_name')})")
    try:
        tg("sendMessage", {"chat_id": admin(), "reply_markup": {"remove_keyboard": True},
                           "text": "🧹 Botning eski ombor sozlamalari va tugmalari o'chirildi. Endi u faqat Reels uchun ishlaydi."})
    except Exception as e:
        print(f"Admin'ga yozib bo'lmadi (botga /start yozilganmi?): {e}")


def reset():
    """Botga qo'shilgan tavsif va buyruqlarni olib tashlaydi."""
    tg("deleteMyCommands", {})
    tg("setMyDescription", {"description": ""})
    tg("setMyShortDescription", {"short_description": ""})
    print("Bot sozlamalari tozalandi")


if __name__ == "__main__":
    (ROOT / "out").mkdir(exist_ok=True)
    {"draft": draft, "inbox": inbox, "cleanup": cleanup, "reset": reset}[sys.argv[1]]()
