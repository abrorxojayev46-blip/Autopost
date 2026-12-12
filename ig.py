"""
Instagram'ga Reels joylash (Instagram API with Instagram Login).

Kerakli secret:  IG_ACCESS_TOKEN  - Meta developer panelidan olingan uzoq muddatli token
Token 60 kun yashaydi. refresh_token() uni yangilab, repodagi shifrlangan faylga saqlaydi,
shuning uchun bir marta sozlansa, o'zi yangilanib turadi.
"""
import base64
import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = os.environ.get("IG_API_VERSION", "v23.0")
GRAPH = f"https://graph.instagram.com/{API}"
TOKEN_FILE = Path(__file__).with_name("ig_token.enc")


# ---------------------------------------------------------------- token saqlash
def _fernet():
    from cryptography.fernet import Fernet
    seed = ("autopost-ig:" + os.environ["TELEGRAM_BOT_TOKEN"]).encode()
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(seed).digest()))


def get_token():
    if TOKEN_FILE.exists():
        try:
            return _fernet().decrypt(TOKEN_FILE.read_bytes()).decode()
        except Exception:
            pass
    tok = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    if not tok:
        raise RuntimeError("IG_ACCESS_TOKEN secret qo'shilmagan")
    return tok


def save_token(tok):
    TOKEN_FILE.write_bytes(_fernet().encrypt(tok.encode()))


def refresh_token():
    tok = get_token()
    url = "https://graph.instagram.com/refresh_access_token?" + urllib.parse.urlencode(
        {"grant_type": "ig_refresh_token", "access_token": tok})
    data = _get(url)
    save_token(data["access_token"])
    print(f"Instagram token yangilandi, {int(data.get('expires_in', 0)) // 86400} kun amal qiladi")


# ---------------------------------------------------------------- HTTP
def _req(url, data=None, headers=None, method=None, timeout=120):
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Instagram HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:500]}")


def _get(url):
    return _req(url)


def _post(url, params):
    return _req(url, data=urllib.parse.urlencode(params).encode(), method="POST")


# ---------------------------------------------------------------- joylash
def publish_reel(video_path, caption):
    tok = get_token()
    me = _get(f"{GRAPH}/me?fields=user_id,username&access_token={tok}")
    uid = me.get("user_id") or me["id"]

    container = _post(f"{GRAPH}/{uid}/media", {
        "media_type": "REELS", "upload_type": "resumable", "caption": caption,
        "share_to_feed": "true", "access_token": tok})
    cid = container["id"]
    upload_uri = container.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{API}/{cid}"

    data = Path(video_path).read_bytes()
    _req(upload_uri, data=data, method="POST", timeout=300, headers={
        "Authorization": f"OAuth {tok}", "offset": "0", "file_size": str(len(data))})

    for _ in range(40):  # ~6-7 daqiqagacha qayta ishlashni kutamiz
        st = _get(f"{GRAPH}/{cid}?fields=status_code,status&access_token={tok}")
        code = st.get("status_code")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram videoni qabul qilmadi: {st}")
        time.sleep(10)
    else:
        raise RuntimeError("Instagram videoni juda uzoq qayta ishladi")

    res = _post(f"{GRAPH}/{uid}/media_publish", {"creation_id": cid, "access_token": tok})
    print(f"Instagram'ga joylandi: media_id={res.get('id')} (@{me.get('username')})")
    return res.get("id")


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["refresh"]:
        refresh_token()
