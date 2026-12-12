"""
Avtomatik iqtibos kanali.
Har ishga tushganda: Gemini bilan yangi o'zbekcha iqtibos yozadi -> Telegram kanalga joylaydi.

Kerakli GitHub Secrets:
  TELEGRAM_BOT_TOKEN   - @BotFather bergan token
  TELEGRAM_CHANNEL     - kanal manzili, masalan @mening_kanalim
  GEMINI_API_KEY       - aistudio.google.com dan bepul kalit
Ixtiyoriy:
  GEMINI_MODEL         - standart: gemini-flash-latest
  POST_KIND            - short | long (standart: short)
"""
import json
import os
import random
import sys
import time
import urllib.request
import urllib.error
from pathlib import Path

HISTORY_FILE = Path(__file__).with_name("history.json")
MAX_HISTORY = 300

TOPICS = [
    "sog'inch", "ayriliq", "jimgina sevish", "unutolmaslik", "kutish",
    "tun va o'ylar", "eski xotiralar", "aytilmagan so'zlar", "yolg'izlik",
    "qadrlash", "kech qolgan tushunish", "o'zgargan odamlar", "sadoqat",
    "umid", "xotirjamlik istagi", "do'stlik", "ona va oila mehri", "yangi yil orzulari",
]

STYLE_EXAMPLES = """\
- Ba'zan eng ko'p gapirgim kelgan odamga eng kam yozaman.
- Sen ketding, lekin har kechasi o'sha ko'cha chiroqlari seni eslatadi.
- Kel, hech narsa demaylik. Shunchaki jim o'tiraylik, bu ham yetadi.
- Odamlar o'zgarmaydi deyishadi. Yo'q, o'zgarishadi. Faqat biz uchun emas.
"""

SHORT_PROMPT = """Sen o'zbek tilidagi mashhur Telegram va Instagram kanallari uchun his-tuyg'uli iqtiboslar yozadigan muallifsan.
Mavzu: {topic}.

Talablar:
- Faqat o'zbek tilida, LOTIN yozuvida (o', g', sh, ch harflari to'g'ri bo'lsin).
- 1-3 gap, ko'pi bilan 160 belgi.
- Oddiy, samimiy, kundalik tilda. Balandparvoz so'zlar va she'riy qofiya kerak emas.
- Bitta aniq fikr bo'lsin. Har bir gap oldingisini davom ettirsin, mantiqan bog'liq bo'lsin.
- O'zbekcha grammatikaga qat'iy rioya qil, tarjimaga o'xshagan iboralar ishlatma.
- Ko'proq "sen", "biz", "men" deb murojaat qil: o'quvchi uni yaqin odamiga yuborgisi kelsin.
- Mutlaqo yangi bo'lsin, mashhur iqtiboslarni ko'chirma.
- Xeshteg, qo'shtirnoq, emoji, izoh YOZMA. Faqat iqtibosning o'zini qaytar.
- Oxiriga ba'zan "..", "..)" yoki ")" qo'yish mumkin.

Uslub namunalari (ularni takrorlama):
{examples}
Oldin yozilganlar (bularga o'xshatma):
{recent}
"""

LONG_PROMPT = """Sen o'zbek tilidagi mashhur Telegram kanali uchun qisqa, his-tuyg'uli hikoyachalar yozadigan muallifsan.
Mavzu: {topic}.

Talablar:
- Faqat o'zbek tilida, LOTIN yozuvida.
- Birinchi shaxsda ("men"), 4-7 gap, 350-600 belgi.
- Samimiy, oddiy tilda, aniq kichik detallar bilan (chiroq, telefon, ko'cha, choy, rasm...).
- Oxirgi gap kuchli va eslab qolinadigan bo'lsin.
- Mutlaqo yangi bo'lsin. Xeshteg, emoji, sarlavha, izoh YOZMA. Faqat matnni qaytar.

Oldin yozilganlar (bularga o'xshatma):
{recent}
"""


def pick_topic():
    """Yaxshi natija bergan mavzular ko'proq tanlanadi, lekin 25% holatda yangi narsa sinab ko'riladi."""
    wf = Path(__file__).with_name("topic_weights.json")
    weights = {}
    if wf.exists():
        try:
            weights = json.loads(wf.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    if not weights or random.random() < 0.25:
        return random.choice(TOPICS)
    ws = [max(0.05, weights.get(t, 1.0)) ** 2 for t in TOPICS]
    return random.choices(TOPICS, weights=ws, k=1)[0]


def load_history():
    if HISTORY_FILE.exists():
        try:
            return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []
    return []


def save_history(items):
    HISTORY_FILE.write_text(
        json.dumps(items[-MAX_HISTORY:], ensure_ascii=False, indent=1),
        encoding="utf-8",
    )


def http_json(url, payload, retries=3):
    data = json.dumps(payload).encode("utf-8")
    last_err = None
    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            last_err = f"HTTP {e.code}: {body[:400]}"
            if e.code == 400 and "thinking" in body.lower() and "thinkingConfig" in json.dumps(payload):
                payload.get("generationConfig", {}).pop("thinkingConfig", None)   # model bu sozlamani bilmasa
                data = json.dumps(payload).encode("utf-8")
                continue
            if e.code < 500 and e.code != 429:
                break
        except (urllib.error.URLError, TimeoutError, OSError) as e:   # tarmoq uzilishi yoki javob kechikishi
            last_err = f"{type(e).__name__}: {e}"
        time.sleep(5 * (attempt + 1))
    raise RuntimeError(last_err)


EDITOR_PROMPT = """Sen tajribali o'zbek tili muharririsan. Quyidagi iqtibos Telegram/Instagram uchun yozilgan.

Qattiq tekshir:
1. Grammatika va qo'shimchalar to'g'rimi (masalan "qaytmaydiganingni" emas "qaytmasligingni")?
2. Gaplar bir-biriga mantiqan bog'langanmi, fikr oxirigacha tushunarli va aniqmi?
3. O'zbekcha tabiiy, odamlar haqiqatan shunday gapiradimi (tarjimaga o'xshamasin)?
4. Kayfiyati bir xilmi, oxirgi gap kuchli yakunlaydimi?

Javob formati (faqat bittasi):
- Iqtibos mukammal bo'lsa yoki kichik tuzatish yetarli bo'lsa: faqat tayyor, tuzatilgan iqtibosning o'zini yoz (lotin yozuvida, izohsiz).
- Ma'nosi chalkash, mantiqsiz yoki tuzatib bo'lmaydigan bo'lsa: faqat RAD so'zini yoz.

Iqtibos:
{text}"""


def edit_quote(text):
    """Ikkinchi bosqich: AI muharrir tekshiradi. Tuzatilgan matn yoki None (rad etildi) qaytaradi."""
    key = os.environ["GEMINI_API_KEY"]
    model = os.environ.get("GEMINI_MODEL", "gemini-flash-latest")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    out = http_json(url, {"contents": [{"parts": [{"text": EDITOR_PROMPT.format(text=text)}]}],
                          "generationConfig": {"temperature": 0.2, "maxOutputTokens": 1024,
                                               "thinkingConfig": {"thinkingBudget": 0}}})
    res = out["candidates"][0]["content"]["parts"][0]["text"].strip().strip('"“”«» \n')
    if not res or res.upper().startswith("RAD"):
        return None
    return res


def generate(kind, history):
    key = os.environ["GEMINI_API_KEY"]
    model = os.environ.get("GEMINI_MODEL", "gemini-flash-latest")
    recent = "\n".join(f"- {h['text'][:120]}" for h in history[-25:]) or "- (hali yo'q)"
    topic = pick_topic()
    template = LONG_PROMPT if kind == "long" else SHORT_PROMPT
    prompt = template.format(topic=topic, examples=STYLE_EXAMPLES, recent=recent)

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 1.0, "maxOutputTokens": 2048,
                             "thinkingConfig": {"thinkingBudget": 0}},
    }
    existing = {h["text"] for h in history}
    for _ in range(4):
        out = http_json(url, payload)
        try:
            text = out["candidates"][0]["content"]["parts"][0]["text"].strip()
        except (KeyError, IndexError):
            raise RuntimeError(f"Gemini javobi kutilmagan: {json.dumps(out)[:400]}")
        text = text.strip('"“”«» \n')
        try:
            edited = edit_quote(text)
        except Exception as e:  # muharrir ishlamasa, asl matn bilan davom etamiz
            print(f"Muharrir ishlamadi: {e}")
            edited = text
        if edited is None:
            print(f"Muharrir rad etdi: {text}")
            continue
        if edited != text:
            print(f"Muharrir tuzatdi:\n  oldin: {text}\n  keyin: {edited}")
        text = edited
        limit = 700 if kind == "long" else 220
        if text and text not in existing and len(text) <= limit:
            return text, topic
    raise RuntimeError("Mos iqtibos yaratilmadi")


def translate_en(text):
    """Iqtibosni tabiiy, his-tuyg'uli ingliz tiliga o'giradi (Instagram caption uchun)."""
    key = os.environ["GEMINI_API_KEY"]
    model = os.environ.get("GEMINI_MODEL", "gemini-flash-latest")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    prompt = ("Translate this Uzbek quote into natural, emotional English, as it would appear "
              "in a popular sad-quotes Instagram caption. Keep it short and keep the ending "
              "punctuation style (.. or ..) ). Return ONLY the translation, no quotes or notes.\n\n" + text)
    out = http_json(url, {"contents": [{"parts": [{"text": prompt}]}],
                          "generationConfig": {"temperature": 0.4, "maxOutputTokens": 512,
                                               "thinkingConfig": {"thinkingBudget": 0}}})
    return out["candidates"][0]["content"]["parts"][0]["text"].strip().strip('"“”')


def post_telegram(text):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    channel = os.environ["TELEGRAM_CHANNEL"]
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    res = http_json(url, {"chat_id": channel, "text": text})
    if not res.get("ok"):
        raise RuntimeError(f"Telegram xatosi: {res}")
    return res["result"]["message_id"]


def post_telegram_video(path, caption="", chat_id=None):
    """Videoni multipart/form-data bilan yuboradi (tashqi kutubxonasiz)."""
    import uuid
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    channel = os.environ["TELEGRAM_CHANNEL"]
    boundary = uuid.uuid4().hex
    fields = {"chat_id": chat_id or channel, "caption": caption, "supports_streaming": "true",
              "width": "1080", "height": "1920"}
    body = b""
    for k, v in fields.items():
        body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n").encode()
    body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"video\"; filename=\"reel.mp4\"\r\n"
             "Content-Type: video/mp4\r\n\r\n").encode() + Path(path).read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendVideo", data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=180) as resp:
        res = json.loads(resp.read().decode())
    if not res.get("ok"):
        raise RuntimeError(f"Telegram xatosi: {res}")
    return res["result"]["message_id"]


def main():
    kind = (os.environ.get("POST_KIND", "short").strip() or "short").lower()
    dry = "--dry-run" in sys.argv
    history = load_history()
    text, topic = generate("short" if kind == "reel" else kind, history)
    print(f"[{kind} | {topic}]\n{text}\n")
    if kind == "reel":
        os.environ["SILENT_REEL"] = "1"  # musiqani foydalanuvchi o'zi qo'shadi
        from reel import make_reel
        out = Path(__file__).with_name("out")
        out.mkdir(exist_ok=True)
        try:
            video = make_reel(text, out / "reel.mp4")
            (out / "caption.txt").write_text(text, encoding="utf-8")
        except Exception as e:
            print(f"Reel yasalmadi, oddiy post joylanadi: {e}")
            kind = "short"
    if dry:
        print("Dry run: joylanmadi.")
        return
    if kind == "reel":
        # kanal videosi to'g'ridan-to'g'ri kanalga emas, egasiga yuboriladi
        admin_chat = os.environ.get("ADMIN_CHAT_ID", "").strip()
        if not admin_chat:
            raise RuntimeError("ADMIN_CHAT_ID secret qo'shilmagan")
        msg_id = post_telegram_video(video, chat_id=admin_chat, caption=(
            "📢 KANAL UCHUN video\n\nMusiqa qo'shib, " + os.environ["TELEGRAM_CHANNEL"] + " kanaliga joylang."))
    else:
        msg_id = post_telegram(text)
    history.append({"text": text, "kind": kind, "topic": topic, "msg_id": msg_id, "ts": int(time.time())})
    save_history(history)
    print(f"Joylandi, message_id={msg_id}")


if __name__ == "__main__":
    main()
