# Attestatsiya Boti — Telegram bot

O'qituvchilar uchun attestatsiya (malaka oshirish) imtihoniga tayyorlanishda
yordam beruvchi Telegram bot. Pedagogika-psixologiya va fanlar bo'yicha
attestatsiya darajasidagi test savollari + erkin savollarga AI (Claude) yordamida
javob berish imkoniyati bilan.

## Savollar bazasi (jami 4 860 ta attestatsiya savoli)

- Ona tili va adabiyot: 1 929 ta
- Fizika: 1 351 ta
- Matematika: 586 ta
- Pedagogika va psixologiya: 303 ta
- Ingliz tili: 278 ta
- Tarix: 203 ta
- Biologiya: 140 ta
- Kimyo: 70 ta

## Ishga tushirish

```bash
pip install -r requirements.txt
cp .env.example .env
# .env fayliga TELEGRAM_BOT_TOKEN va (ixtiyoriy) ANTHROPIC_API_KEY kiriting
python bot.py
```

## Buyruqlar

- `/start`, `/test` — yo'nalishlar ro'yxati va har bir fandagi savollar soni
- `/stats`, `/savollar` — har bir fan bo'yicha savollar statistikasi
- `/help`, `/yordam` — qo'llanma
