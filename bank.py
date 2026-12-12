"""
Kanalning eski (odam yozgan) iqtiboslari banki.
Videolar uchun avval shu yerdan olinadi, har biri faqat bir marta. Tugasa AI yozadi.
"""
import json
import random
import re
from pathlib import Path

ROOT = Path(__file__).parent
BANK = ROOT / "style_examples.json"
USED = ROOT / "bank_used.json"

CYR = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "j", "з": "z", "и": "i",
    "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t",
    "у": "u", "ф": "f", "х": "x", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "'", "ы": "i", "ь": "",
    "э": "e", "ю": "yu", "я": "ya", "ў": "o'", "қ": "q", "ғ": "g'", "ҳ": "h",
}


def to_latin(text):
    """O'zbek kirill -> lotin (videodagi shriftlar va bir xil ko'rinish uchun)."""
    if not re.search(r"[А-Яа-яЁёЎўҚқҒғҲҳ]", text):
        return text
    out = []
    prev = " "
    for ch in text:
        low = ch.lower()
        if low == "е" and (not prev.isalpha() or prev.lower() in "аеёиоуўэюя"):
            rep = "ye"                       # so'z boshida va unlidan keyin "ye"
        elif low in CYR:
            rep = CYR[low]
        else:
            rep = ch
        if ch.isupper() and rep:
            rep = rep[0].upper() + rep[1:]
        out.append(rep)
        prev = ch
    return "".join(out)


def ensure_bank():
    if not BANK.exists():
        try:
            from stats import build_style_examples
            build_style_examples()
        except Exception as e:
            print(f"Bank yig'ilmadi: {e}")


def take(max_len=220):
    """Ishlatilmagan iqtibosni qaytaradi (lotinda) yoki None."""
    ensure_bank()
    if not BANK.exists():
        return None
    items = [x["text"] if isinstance(x, dict) else x for x in json.loads(BANK.read_text(encoding="utf-8"))]
    used = set(json.loads(USED.read_text(encoding="utf-8"))) if USED.exists() else set()
    service = re.compile(r"^(channel (created|photo|name|title|description)|.*(pinned|joined))", re.I)
    def incomplete(t):   # davomi ovoz/rasmda qolgan chala matnlar
        t = t.strip()
        return t.endswith((":", ",", "-", "—", "–")) or len(t.split()) < 3 or bool(re.search(r"davomi|продолжение|👇|⬇️", t, re.I))
    fresh = [t for t in items if t not in used and 12 <= len(t) <= max_len
             and not service.match(t.strip()) and not incomplete(t)]
    if not fresh:
        return None
    t = random.choice(fresh)
    used.add(t)
    USED.write_text(json.dumps(sorted(used), ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Kanal bankidan iqtibos (qolgan: {len(fresh) - 1})")
    return to_latin(t)
