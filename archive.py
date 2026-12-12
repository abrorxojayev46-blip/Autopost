"""
Kanal arxivi: zaxira -> tozalash -> eski postlarni asta-sekin qaytarish.

  python archive.py backup   - @kanal dagi 1..HUMAN_MAX_ID postlarni BACKUP_CHAT ga to'liq nusxalaydi
                               (matn, rasm, video, ovoz - hammasi). Takror ishga tushirsa davom ettiradi.
  python archive.py wipe     - asosiy kanaldagi barcha postlarni o'chiradi (faqat zaxira tugagan bo'lsa!)
  python archive.py repost   - zaxiradan eng eski, hali qaytarilmagan bitta postni kanalga joylaydi
  python archive.py status   - holatni sizga yozadi

Secretlar: TELEGRAM_BOT_TOKEN, TELEGRAM_CHANNEL, BACKUP_CHAT, ADMIN_CHAT_ID
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent
MAP = ROOT / "backup_map.json"
MAX_ID = int(os.environ.get("HUMAN_MAX_ID", "278"))


def tg(method, params, ok_errors=()):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}",
                                 data=json.dumps(params).encode(), headers={"Content-Type": "application/json"})
    for attempt in range(8):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode())["result"]
        except urllib.error.HTTPError as e:
            body = json.loads(e.read().decode() or "{}")
            if e.code == 429:                                   # Telegram "sekinroq" desa, kutamiz
                time.sleep(body.get("parameters", {}).get("retry_after", 5) + 1)
                continue
            desc = body.get("description", "")
            if any(x in desc for x in ok_errors):
                return None
            if e.code >= 500:
                time.sleep(5 * (attempt + 1)); continue
            raise RuntimeError(f"{method}: {desc}")
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            print(f"Tarmoq uzildi ({e}), qayta urinaman...")      # ulanish uzilsa kutib qayta urinamiz
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"{method}: juda ko'p urinish")


def load():
    return json.loads(MAP.read_text(encoding="utf-8")) if MAP.exists() else {"copied": {}, "missing": [], "reposted": []}


def save(m):
    MAP.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")


def notify(text):
    admin = os.environ.get("ADMIN_CHAT_ID")
    if admin:
        tg("sendMessage", {"chat_id": int(admin), "text": text})


def latest_id():
    """Kanaldagi eng oxirgi post raqami (ochiq t.me/s sahifasidan)."""
    import re
    name = os.environ["TELEGRAM_CHANNEL"].lstrip("@")
    req = urllib.request.Request(f"https://t.me/s/{name}", headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        ids = [int(x) for x in re.findall(r'data-post="[^/"]+/(\d+)"', r.read().decode("utf-8", "replace"))]
    return max(ids) if ids else MAX_ID


def backup():
    m = load()
    ch, dst = os.environ["TELEGRAM_CHANNEL"], os.environ["BACKUP_CHAT"]
    try:
        upto = max(MAX_ID, latest_id())
    except Exception as e:
        print(f"Oxirgi post raqamini aniqlab bo'lmadi: {e}"); upto = m.get("upto", MAX_ID)
    m["upto"] = upto; save(m)
    done_ids = set(map(int, m["copied"])) | set(m["missing"])
    started = time.time()
    for mid in range(1, upto + 1):
        if mid in done_ids:
            continue
        if time.time() - started > 40 * 60:                     # bitta run 40 daqiqadan oshmasin
            print("Vaqt tugadi, keyingi run davom ettiradi")
            break
        res = tg("copyMessage", {"chat_id": dst, "from_chat_id": ch, "message_id": mid,
                                 "disable_notification": True},
                 ok_errors=("message to copy not found", "message can't be copied", "MESSAGE_ID_INVALID"))
        if res is None:
            m["missing"].append(mid)
        else:
            m["copied"][str(mid)] = res["message_id"]
        save(m)
        time.sleep(3.2)                                          # kanalga daqiqasiga ~20 xabar chegarasi
    left = upto - len(m["copied"]) - len(m["missing"])
    msg = (f"💾 Zaxira: {len(m['copied'])} ta post nusxalandi, {len(m['missing'])} ta bo'sh/xizmat xabari o'tkazildi."
           + (f" Yana {left} ta qoldi, workflow'ni qayta ishga tushiring." if left > 0 else " ✅ Zaxira tugadi."))
    print(msg); notify(msg)


def wipe():
    m = load()
    upto = m.get("upto", MAX_ID)
    try:
        if latest_id() > upto:
            raise RuntimeError("Zaxiradan keyin kanalga yangi post qo'shilgan. Avval 'backup' ni yana bir marta bajaring")
    except RuntimeError:
        raise
    except Exception:
        pass
    if upto - len(m["copied"]) - len(m["missing"]) > 0:
        raise RuntimeError("Zaxira hali tugamagan, avval 'backup' ni oxirigacha bajaring")
    ch = os.environ["TELEGRAM_CHANNEL"]
    upto = int(os.environ.get("WIPE_UPTO", str(upto + 50)))
    deleted_calls = 0
    for start in range(1, upto + 1, 100):
        ids = list(range(start, min(start + 100, upto + 1)))
        tg("deleteMessages", {"chat_id": ch, "message_ids": ids}, ok_errors=("message to delete not found", "message can't be deleted"))
        deleted_calls += 1
        time.sleep(1)
    m["wiped"] = True; save(m)
    msg = ("🧹 Kanal tozalandi. Agar ba'zi eski postlar qolgan bo'lsa (Telegram 48 soatdan eski postlarni "
           "botga o'chirishga ruxsat bermasligi mumkin), ularni kanalda belgilab, qo'lda o'chiring.")
    print(msg); notify(msg)


def repost():
    m = load()
    if not m.get("wiped"):
        print("Kanal hali tozalanmagan, eski postlar qaytarilmaydi"); return
    pending = sorted((int(k), v) for k, v in m["copied"].items() if int(k) not in m["reposted"])
    if not pending:
        print("Qaytariladigan post qolmadi"); return
    old_id, backup_id = pending[0]
    tg("copyMessage", {"chat_id": os.environ["TELEGRAM_CHANNEL"], "from_chat_id": os.environ["BACKUP_CHAT"],
                       "message_id": backup_id})
    m["reposted"].append(old_id); save(m)
    print(f"Eski post #{old_id} qaytarildi, qoldi: {len(pending) - 1}")


def status():
    m = load()
    msg = (f"📦 Arxiv holati\nNusxalangan: {len(m['copied'])}\nBo'sh/xizmat: {len(m['missing'])}\n"
           f"Kanalga qaytarilgan: {len(m['reposted'])}\nQaytarish navbatida: {len(m['copied']) - len(m['reposted'])}")
    print(msg); notify(msg)


if __name__ == "__main__":
    {"backup": backup, "wipe": wipe, "repost": repost, "status": status}[sys.argv[1]]()
