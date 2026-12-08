# Ta'lim Boti — Telegram bot

Maktab o'quvchilari va talabalar uchun barcha asosiy fanlardan nazariy va
amaliy ma'lumot beruvchi Telegram bot. Tugmalar orqali fan/mavzu tanlash
(tayyor material) + erkin savollarga AI (Claude) yordamida javob berish
imkoniyati bilan.

## Nima bor

- 8 ta fan bo'yicha tayyor mavzular (har birida 3 tadan namuna):
  Matematika, Fizika, Kimyo, Biologiya, Tarix, Ona tili va adabiyot,
  Ingliz tili, Geografiya — `content/*.json` fayllarida.
- Har bir mavzuda: **nazariya** (tushuntirish) + **amaliyot** (misol/yechim).
- Foydalanuvchi oddiy xabar yozsa (masalan: "Trigonometriya nima?"),
  bot AI orqali erkin javob beradi — demak bot faqat 24 ta mavzu bilan
  cheklanib qolmaydi.

## 1-qadam: Bot tokenini olish (@BotFather)

1. Telegram'da **@BotFather** ga yozing.
2. `/newbot` buyrug'ini yuboring, botga nom va username bering
   (username `bot` bilan tugashi kerak, masalan `IdealTalimBot`).
3. BotFather sizga token beradi, masalan:
   `7123456789:AAHk...` — buni saqlab qo'ying, hech kimga bermang.

## 2-qadam: AI kalitini olish (ixtiyoriy, lekin tavsiya etiladi)

AI javob-javob xizmati uchun Anthropic (Claude) API kaliti kerak:

1. https://console.anthropic.com saytiga kiring, hisob oching.
2. "API Keys" bo'limidan yangi kalit yarating.
3. Hisobingizga biroz mablag' qo'shing (foydalanish pullik, lekin juda arzon —
   taxminan har 1000 ta savol-javob uchun $1 dan kam sarflanadi, chunki
   `claude-haiku` modeli ishlatiladi).

AI kaliti bo'lmasa ham bot ishlayveradi — faqat tayyor mavzular (tugmalar
orqali) ko'rsatiladi, erkin savollarga esa "AI sozlanmagan" degan xabar
qaytaradi.

## 3-qadam: Botni sozlash

```bash
cd telegram_bot
pip install -r requirements.txt
cp .env.example .env
# .env faylni oching va TELEGRAM_BOT_TOKEN, ANTHROPIC_API_KEY qiymatlarini kiriting
python bot.py
```

Bot ishga tushgach, Telegram'da botingizni toping (username orqali) va
`/start` ni bosing.

## 4-qadam: Qayerda doimiy ishlatish (hosting)

Kompyuteringiz o'chirilganda bot ham to'xtaydi, shuning uchun uni 24/7
ishlashi uchun biror joyga joylashtirish kerak. Eng oddiy va arzon
variantlar (murakkablik darajasi bo'yicha):

1. **Railway.app yoki Render.com (tavsiya etiladi, boshlovchilar uchun)**
   — GitHub'ga kodingizni yuklaysiz, ular avtomatik ishga tushiradi.
   Oyiga bir necha dollar yoki bepul limit bilan ishlaydi. Interfeys orqali
   `.env` o'zgaruvchilarini (token, API kalit) kiritasiz — kod yozish shart emas.
2. **Arzon VPS (masalan, Timeweb, Beget, DigitalOcean)** — to'liq nazorat
   beradi, oyiga ~$4-5. Serverga ulanib, `python bot.py` ni orqa fonda
   (`systemd` yoki `screen`/`tmux` yordamida) doimiy ishlatasiz.
3. **O'z kompyuteringiz/serveringiz** — agar doimiy ishlab turadigan
   kompyuter yoki server bo'lsa, shunchaki shu yerda ishga tushirsangiz
   ham bo'laveradi.

Agar xohlasangiz, Railway yoki biror VPSga joylashtirish bo'yicha
qadam-baqadam yo'riqnoma ham tayyorlab beraman — shunchaki qaysi
variantni tanlaganingizni ayting.

## Yangi fan yoki mavzu qo'shish

`content/` papkasiga yangi `.json` fayl qo'shing (boshqalarga o'xshash
tuzilishda: `nomi` va `mavzular` ro'yxati, har bir mavzuda `sarlavha`,
`nazariya`, `amaliyot`). Botni qayta ishga tushirganda u avtomatik
ko'rinadi — kodga tegishning hojati yo'q.

## Fayllar tuzilishi

```
telegram_bot/
  bot.py              — asosiy bot kodi
  requirements.txt     — kerakli kutubxonalar
  .env.example         — token/kalitlar namunasi (nusxa oling: .env qiling)
  content/
    matematika.json
    fizika.json
    kimyo.json
    biologiya.json
    tarix.json
    ona_tili.json
    ingliz_tili.json
    geografiya.json
```
