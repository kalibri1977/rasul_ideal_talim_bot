"""
Ta'lim Boti — maktab o'quvchilari va talabalar uchun barcha fanlardan
nazariy va amaliy ma'lumot beruvchi Telegram bot.

Ishlash tartibi:
  - /start bosilganda fanlar ro'yxati chiqadi (inline tugmalar)
  - Fan tanlansa, o'sha fandagi mavzular ro'yxati chiqadi
  - Mavzu tanlansa, nazariya + amaliyot (misol) ko'rsatiladi
  - Foydalanuvchi oddiy matn/savol yozsa (masalan, "integral nima?"),
    bot AI (Claude) yordamida erkin javob beradi

Ishga tushirish:
  1) requirements.txt dagi kutubxonalarni o'rnating
  2) .env faylida TELEGRAM_BOT_TOKEN va ANTHROPIC_API_KEY ni kiriting
  3) python bot.py

Batafsil: README.md faylini o'qing.
"""

import json
import logging
import os
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).parent
CONTENT_DIR = BASE_DIR / "content"

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
AI_MODEL = os.environ.get("AI_MODEL", "claude-haiku-4-5")

# ----------------------------------------------------------------------
# Fanlarni yuklash
# ----------------------------------------------------------------------

SUBJECTS: dict[str, dict] = {}


def load_subjects() -> None:
    """content/ papkasidagi barcha .json fayllarni yuklaydi."""
    SUBJECTS.clear()
    for file in sorted(CONTENT_DIR.glob("*.json")):
        with open(file, encoding="utf-8") as f:
            data = json.load(f)
        SUBJECTS[file.stem] = data
    logger.info("Yuklandi: %d ta fan (%s)", len(SUBJECTS), ", ".join(SUBJECTS))


# ----------------------------------------------------------------------
# AI yordamchi (erkin savollar uchun)
# ----------------------------------------------------------------------

_anthropic_client = None


def get_ai_client():
    global _anthropic_client
    if _anthropic_client is None and ANTHROPIC_API_KEY:
        import anthropic

        _anthropic_client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    return _anthropic_client


AI_SYSTEM_PROMPT = (
    "Sen maktab o'quvchilari va talabalar uchun ta'lim yordamchisisan. "
    "Savollarga o'zbek tilida, sodda, aniq va tushunarli tarzda javob ber. "
    "Imkon qadar misollar bilan tushuntir. Javobing juda uzun bo'lmasin "
    "(400-500 so'zdan oshmasin), lekin to'liq va foydali bo'lsin. "
    "Agar savol matematik/fizik hisob-kitob bo'lsa, yechim qadamlarini ko'rsat."
)


async def ask_ai(question: str) -> str:
    client = get_ai_client()
    if client is None:
        return (
            "Kechirasiz, AI javob xizmati hozircha sozlanmagan "
            "(ANTHROPIC_API_KEY kiritilmagan). Iltimos, /start orqali "
            "fan va mavzuni tanlab ko'ring, yoki botni sozlagan odamga murojaat qiling."
        )
    try:
        resp = client.messages.create(
            model=AI_MODEL,
            max_tokens=800,
            system=AI_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": question}],
        )
        return resp.content[0].text
    except Exception as e:  # noqa: BLE001
        logger.exception("AI so'rovida xatolik")
        return (
            "Kechirasiz, javob berishda xatolik yuz berdi. "
            f"Birozdan so'ng qayta urinib ko'ring.\n(Texnik: {e})"
        )


# ----------------------------------------------------------------------
# Handlerlar
# ----------------------------------------------------------------------

WELCOME_TEXT = (
    "\U0001F393 <b>Assalomu alaykum!</b>\n\n"
    "Men — barcha fanlardan nazariy va amaliy ma'lumot beruvchi ta'lim botiman.\n\n"
    "✅ Fanni tanlang va mavzular bo'yicha nazariya + misollarni ko'ring\n"
    "✅ Yoki menga to'g'ridan-to'g'ri savol yozing — AI yordamida javob beraman\n\n"
    "Boshlash uchun pastdagi fanlardan birini tanlang \U0001F447"
)


def subjects_keyboard() -> InlineKeyboardMarkup:
    buttons = []
    row = []
    for key, data in SUBJECTS.items():
        row.append(InlineKeyboardButton(data["nomi"], callback_data=f"subj:{key}"))
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    return InlineKeyboardMarkup(buttons)


def topics_keyboard(subject_key: str) -> InlineKeyboardMarkup:
    data = SUBJECTS[subject_key]
    buttons = [
        [
            InlineKeyboardButton(
                topic["sarlavha"], callback_data=f"topic:{subject_key}:{i}"
            )
        ]
        for i, topic in enumerate(data["mavzular"])
    ]
    buttons.append([InlineKeyboardButton("⬅️ Fanlarga qaytish", callback_data="back:subjects")])
    return InlineKeyboardMarkup(buttons)


def topic_nav_keyboard(subject_key: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("⬅️ Mavzular ro'yxati", callback_data=f"subj:{subject_key}")],
            [InlineKeyboardButton("\U0001F3E0 Fanlarga qaytish", callback_data="back:subjects")],
        ]
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        WELCOME_TEXT, parse_mode=ParseMode.HTML, reply_markup=subjects_keyboard()
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "\U0001F4D6 <b>Qanday foydalanish:</b>\n\n"
        "/start — fanlar ro'yxatini ko'rsatadi\n"
        "/fanlar — fanlar ro'yxatini qayta chiqaradi\n\n"
        "Fan va mavzuni tugmalar orqali tanlashingiz mumkin, yoki "
        "menga oddiy xabar sifatida har qanday savol yozishingiz mumkin "
        "— masalan: <i>\"Hosila nima uchun kerak?\"</i> yoki "
        "<i>\"Fotosintez jarayonini tushuntirib ber\"</i>.",
        parse_mode=ParseMode.HTML,
    )


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    data = query.data

    if data == "back:subjects":
        await query.edit_message_text(
            WELCOME_TEXT, parse_mode=ParseMode.HTML, reply_markup=subjects_keyboard()
        )
        return

    if data.startswith("subj:"):
        subject_key = data.split(":", 1)[1]
        subject = SUBJECTS.get(subject_key)
        if not subject:
            await query.edit_message_text("Fan topilmadi.")
            return
        await query.edit_message_text(
            f"\U0001F4DA <b>{subject['nomi']}</b>\n\nMavzuni tanlang:",
            parse_mode=ParseMode.HTML,
            reply_markup=topics_keyboard(subject_key),
        )
        return

    if data.startswith("topic:"):
        _, subject_key, idx_str = data.split(":", 2)
        idx = int(idx_str)
        subject = SUBJECTS.get(subject_key)
        if not subject or idx >= len(subject["mavzular"]):
            await query.edit_message_text("Mavzu topilmadi.")
            return
        topic = subject["mavzular"][idx]
        text = (
            f"\U0001F4D8 <b>{subject['nomi']} — {topic['sarlavha']}</b>\n\n"
            f"<b>\U0001F9E0 Nazariya:</b>\n{topic['nazariya']}\n\n"
            f"<b>✏️ Amaliyot:</b>\n{topic['amaliyot']}"
        )
        await query.edit_message_text(
            text, parse_mode=ParseMode.HTML, reply_markup=topic_nav_keyboard(subject_key)
        )
        return


async def free_text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    question = update.message.text
    thinking = await update.message.reply_text("⏳ Javob tayyorlanmoqda...")
    answer = await ask_ai(question)
    await thinking.edit_text(answer)


def main() -> None:
    if not TELEGRAM_BOT_TOKEN:
        raise SystemExit(
            "TELEGRAM_BOT_TOKEN topilmadi. .env faylga botingiz tokenini kiriting "
            "(README.md da qanday olish ko'rsatilgan)."
        )

    load_subjects()

    app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("fanlar", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("yordam", help_command))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, free_text_handler))

    logger.info("Bot ishga tushdi...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
