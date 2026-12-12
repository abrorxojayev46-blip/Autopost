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

def style_examples(n=20):
    """Kanaldagi odam yozgan eski postlardan namunalar. Ko'p ko'rilgan/yoqqanlar ko'proq tanlanadi."""
    f = Path(__file__).with_name("style_examples.json")
    if f.exists():
        try:
            raw = json.loads(f.read_text(encoding="utf-8"))
            items = [x if isinstance(x, dict) else {"text": x, "views": 0, "reactions": 0} for x in raw]
            items = [x for x in items if len(x["text"]) <= 300]
            if len(items) >= 5:
                k = min(n, len(items))
                w = [1 + x.get("views", 0) + 20 * x.get("reactions", 0) for x in items]
                picked, pool, ws = [], items[:], w[:]
                for _ in range(k):                     # og'irlikli, takrorsiz tanlash
                    i = random.choices(range(len(pool)), weights=ws, k=1)[0]
                    picked.append(pool.pop(i)["text"]); ws.pop(i)
                from bank import to_latin
                return "\n".join("- " + to_latin(t).replace("\n", " ") for t in picked)
        except (json.JSONDecodeError, KeyError):
            pass
    return STYLE_EXAMPLES


STYLE_EXAMPLES = """\
- Kitobning birinchi sahifasini ochganimda ham, oxirgisini yopganimda ham, quyosh botganda ham.. hammasida sen bor edingku..
- Menimcha men endi yaxshi narsalar bo'lishini ham kutmay qoydim..)
- Eng yaxshi kunlarimizni hozir unutmoqchi bo'lgan odamlar bilan o'tkazganmiz!
- Yozgim keladi. Keyin eslayman, endi kerakmasman..
- Kuchli bo'lishni emas, kuchli bo'lishga hojat qolmaydigan xotirjam bir yilni xohlayman...
- Biz chiroyli edik-ku..
- Hammasi joyida deyman, aslida hech narsa joyida emas)
- Seni rasmingga qarab yana sog'indim..
- Bekatda har kuni o'sha avtobusni kutaman. U keladi, ketadi. Sen kelmaysan..
"""

SHORT_PROMPT = """Sen o'zbek tilidagi mashhur Telegram va Instagram kanallari uchun his-tuyg'uli iqtiboslar yozadigan muallifsan.
Mavzu: {topic}.

Talablar:
- Faqat o'zbek tilida, LOTIN yozuvida.
- SHE'RIY NASR: ohangdor, his-tuyg'uga to'la, lekin tirik odam kechasi o'z dardini yozgandek.
  Inson qo'li bilan yozilgani sezilib tursin.
- She'riy usullardan foydalan: takror ("...da ham, ...da ham"), ichki ohang, qisqa-uzun gaplar
  almashinuvi, kundalik hayotdan aniq obraz (deraza, choy, ko'cha chirog'i, telefon ekrani, eski rasm,
  bekat, yomg'ir, uyqusiz tun).
- 1-3 gap, ko'pi bilan 170 belgi. Oxiri ko'pincha ".." yoki "..)" bilan.
- AI yozgani bilinib qoladigan narsalar TAQIQLANGAN: tire belgisi (—), "abadiy", "yurak tubida",
  "qalbimning to'rida", "hayot - bu...", ikki qismi bir xil qolipdagi falsafiy jumla, nasihat va xulosa
  chiqarish ("demak", "shuning uchun"), inglizchadan tarjimaga o'xshagan ibora.
- Bitta his, bitta lahza. Hammasini tushuntirib berma, nimadir aytilmay qolsin.

Quyidagilar shu kanalning eng yaxshi postlari. Ularning ovozini, so'z tanlashini, ohangini, uzunligini
va mavzularini diqqat bilan o'rgan va AYNAN SHUNDAY yoz. Shu kanal muallifi yozgandek bo'lsin.
Ularni so'zma-so'z takrorlama va ko'chirma, lekin ruhi bir xil bo'lsin:
{examples}
Oldin yozilganlar (bularga o'xshatma):
{recent}
"""

LONG_PROMPT = """Sen o'zbek tilidagi mashhur Telegram kanali uchun qisqa, his-tuyg'uli hikoyachalar yozadigan muallifsan.
Mavzu: {topic}.

Talablar:
- Faqat o'zbek tilida, LOTIN yozuvida.
- Birinchi shaxsda ("men"), 4-7 gap, 350-600 belgi.
- She'riy nasr: ohangdor, takrorlar bilan, kundalik aniq detallar (chiroq, telefon, ko'cha, choy, rasm...).
- Tirik odam yozgandek bo'lsin. Tire (—), "abadiy", "yurak tubida", nasihat va xulosa TAQIQLANGAN.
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


LITE_MODEL = os.environ.get("GEMINI_LITE_MODEL", "gemini-flash-lite-latest")   # katta bepul limit
BACKUP_MODELS = ["gemini-3.1-flash-lite", "gemma-3-27b-it"]   # band yoki limit tugasa navbatdagilar


def gemini(prompt, temperature=0.7, max_tokens=1024, lite=False):
    """Gemini'ga so'rov. Asosiy model limiti tugasa (429), avtomatik Lite modelga o'tadi."""
    key = os.environ["GEMINI_API_KEY"]
    models = ([LITE_MODEL] if lite else [os.environ.get("GEMINI_MODEL", "gemini-flash-latest"), LITE_MODEL]) + BACKUP_MODELS
    last = None
    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
        cfg = {"temperature": temperature, "maxOutputTokens": max_tokens, "thinkingConfig": {"thinkingBudget": 0}}
        try:
            try:
                out = http_json(url, {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": cfg})
            except RuntimeError as e:
                if "HTTP 400" not in str(e):
                    raise
                cfg.pop("thinkingConfig")          # ba'zi modellar bu sozlamani qabul qilmaydi
                out = http_json(url, {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": cfg})
        except RuntimeError as e:
            last = e
            if any(c in str(e) for c in ("HTTP 429", "HTTP 404", "HTTP 503", "HTTP 500", "HTTP 400")):
                print(f"{model} ishlamadi ({str(e)[:60]}), keyingi model...")
                continue
            raise
        parts = out.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        if parts and parts[0].get("text"):
            return parts[0]["text"].strip()
        last = RuntimeError(f"Bo'sh javob: {json.dumps(out)[:300]}")
    raise last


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


EDITOR_PROMPT = """Sen o'zbek tilini va she'riyatini yaxshi biladigan, Telegram kanallarini o'qiydigan yoshsan.
Quyidagi qisqa matnni o'qi.

Faqat shuni tekshir:
1. Ma'nosi tushunarlimi va gaplar bir-biriga bog'langanmi?
2. O'zbek tilida bunday gapirish mumkinmi (so'z yoki qo'shimcha xatosi ma'noni buzmaydimi)?
3. Odam yozganga o'xshaydimi? AI yozgani bilinib turmaydimi (tire —, "abadiy", "yurak tubida",
   qolipga solingan falsafiy jumla, nasihat)?

MUHIM: she'riy ohang va takrorlar yaxshi, ularni saqla. Matnni qayta yozma, o'z uslubingga o'zgartirma.
- Hammasi yaxshi bo'lsa: matnni o'zgartirmasdan qaytar.
- Faqat bitta-ikkita so'z xatosi bo'lsa: shu so'zlarnigina tuzatib, qolganini o'zgartirmay qaytar.
- Ma'nosiz, chalkash yoki AI yozgani aniq bilinib tursa: faqat RAD deb yoz.

Iqtibos:
{text}"""


def edit_quote(text):
    """Ikkinchi bosqich: AI muharrir tekshiradi. Tuzatilgan matn yoki None (rad etildi) qaytaradi."""
    res = gemini(EDITOR_PROMPT.format(text=text), temperature=0.2, max_tokens=1024, lite=True).strip('"“”«» \n')
    if not res or res.upper().startswith("RAD"):
        return None
    return res


def generate(kind, history):
    recent = "\n".join(f"- {h['text'][:120]}" for h in history[-25:]) or "- (hali yo'q)"
    topic = pick_topic()
    template = LONG_PROMPT if kind == "long" else SHORT_PROMPT
    if kind == "bigquote":   # kattaroq iqtibos: hikoya emas, 2-4 gap
        template = SHORT_PROMPT.replace("- 1-3 gap, ko'pi bilan 170 belgi.",
                                        "- 2-4 gap, 180-320 belgi. Bu HIKOYA EMAS, bitta chuqur fikrli kattaroq iqtibos.")
    prompt = template.format(topic=topic, examples=style_examples(), recent=recent)

    existing = {h["text"] for h in history}
    for _ in range(4):
        text = gemini(prompt, temperature=1.0, max_tokens=2048)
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
        text = edited.replace(" — ", ", ").replace("—", ", ").replace("  ", " ")
        limit = 700 if kind == "long" else 360 if kind == "bigquote" else 200
        if text and text not in existing and len(text) <= limit:
            return text, topic
    raise RuntimeError("Mos iqtibos yaratilmadi")


def translate_en(text):
    """Iqtibosni tabiiy, his-tuyg'uli ingliz tiliga o'giradi (Instagram caption uchun)."""
    prompt = ("Translate this Uzbek quote into natural, emotional English, as it would appear "
              "in a popular sad-quotes Instagram caption. Keep it short and keep the ending "
              "punctuation style (.. or ..) ). Return ONLY the translation, no quotes or notes.\n\n" + text)
    return gemini(prompt, temperature=0.4, max_tokens=512, lite=True).strip('"“”')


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
    text = None
    if kind == "reel":   # kanal videosi: eski (odam yozgan) iqtiboslardan, tugasa AI
        from bank import take
        text, topic = take(), "kanal"
    if not text:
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
