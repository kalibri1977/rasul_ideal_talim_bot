# Attestatsiya Boti — Telegram bot

O'qituvchilar uchun attestatsiya (malaka oshirish) imtihoniga tayyorlanishda
yordam beruvchi Telegram bot. Pedagogika-psixologiya va fan bo'yicha test
savollari + erkin savollarga AI (Claude) yordamida javob berish imkoniyati
bilan.

## Nima bor

- 9 ta yo'nalish bo'yicha test savollari bazasi (jami 169+ savol):
  Pedagogika va psixologiya, Matematika, Fizika, Kimyo, Biologiya, Tarix,
  Ona tili va adabiyot, Ingliz tili, Geografiya.
- Har qaysi yo'nalish tanlansa, bazadan **10 ta tasodifiy savol** bilan test
  boshlanadi (4 variantli: A, B, C, D).
- Javob berilgach darhol to'g'ri/noto'g'ri ko'rsatiladi, oxirida umumiy
  natija (necha % to'g'ri) chiqadi.
- Foydalanuvchi oddiy xabar yozsa (masalan: "Formativ baholash nima?"),
  bot AI orqali erkin javob beradi.

## 1-qadam: Bot tokenini olish (@BotFather)

1. Telegram'da **@BotFather** ga yozing.
2. `/newbot` buyrug'ini yuboring, botga nom va username bering
   (username `bot` bilan tugashi kerak, masalan `IdealAttestatsiyaBot`).
3. BotFather sizga token beradi, masalan:
   `7123456789:AAHk...` — buni saqlab qo'ying, hech kimga bermang.

## 2-qadam: AI kalitini olish (ixtiyoriy, lekin tavsiya etiladi)

AI javob-javob xizmati uchun Anthropic (Claude) API kaliti kerak:

1. https://console.anthropic.com saytiga kiring, hisob oching.
2. "API Keys" bo'limidan yangi kalit yarating.
3. Hisobingizga biroz mablag' qo'shing (foydalanish pullik, lekin juda arzon —
   taxminan har 1000 ta savol-javob uchun $1 dan kam sarflanadi, chunki
   `claude-haiku` modeli ishlatiladi).

AI kaliti bo'lmasa ham bot ishlayveradi — faqat test savollari (tugmalar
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
ishlashi uchun biror joyga joylashtirish kerak (masalan, Railway.app —
GitHub'ga kodingizni yuklaysiz, u avtomatik ishga tushiradi).

## Yangi savol yoki yo'nalish qo'shish

`content/` papkasidagi mos `.json` faylga (yoki `attestatsiya/pedagogika.json`
ga) yangi savol qo'shing — tuzilma:

```json
{
  "savol": "Savol matni?",
  "variantlar": ["A varianti", "B varianti", "C varianti", "D varianti"],
  "javob": 0
}
```

(`javob` — to'g'ri variantning tartib raqami, 0 dan boshlab: 0=A, 1=B, 2=C, 3=D)

Yangi fan uchun `content/` papkasiga yangi `.json` fayl qo'shing:
`{"nomi": "Fan nomi", "savollar": [...]}`. Botni qayta ishga tushirganda
(Railway'da avtomatik) u darhol ko'rinadi.

## Fayllar tuzilishi

```
telegram_bot/
  bot.py                — asosiy bot kodi
  requirements.txt      — kerakli kutubxonalar
  .env.example          — token/kalitlar namunasi (nusxa oling: .env qiling)
  content/
    matematika.json
    fizika.json
    kimyo.json
    biologiya.json
    tarix.json
    ona_tili.json
    ingliz_tili.json
    geografiya.json
  attestatsiya/
    pedagogika.json      — pedagogika va psixologiya savollari
```
