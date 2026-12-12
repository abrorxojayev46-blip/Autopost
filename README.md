# autopost

Telegram kanalga har kuni avtomatik iqtibos joylaydigan tizim (Gemini AI + GitHub Actions).

- 00:01, 18:30 (qisqa iqtibos) va 20:30 (uzun hikoya), Toshkent vaqti
- Kerakli Secrets: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHANNEL`, `GEMINI_API_KEY`
- Qo'lda sinash: Actions → "Avtomatik post" → Run workflow

## Instagram relay
- 10:00 va 16:00: bot musiqasiz Reels qoralamasini shaxsiy chatga yuboradi
- Siz musiqa qo'shib, shu xabarga reply qilib qaytarasiz
- Har soatda bot qaytarilgan videoni Instagram'ga joylaydi va ✅ deb javob beradi
- Qo'shimcha secretlar: `ADMIN_CHAT_ID`, `IG_ACCESS_TOKEN`
- Qo'lda: Actions → "Instagram relay" → Run workflow → task: draft / inbox / refresh
