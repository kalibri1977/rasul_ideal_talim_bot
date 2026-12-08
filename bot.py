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
import random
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
ATTESTATSIYA_DIR = BASE_DIR / "attestatsiya"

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


PEDAGOGIKA: dict = {}


def load_attestatsiya() -> None:
    """attestatsiya/ papkasidagi pedagogika.json faylini yuklaydi (agar bo'lsa)."""
    PEDAGOGIKA.clear()
    path = ATTESTATSIYA_DIR / "pedagogika.json"
    if path.exists():
        with open(path, encoding="utf-8") as f:
            PEDAGOGIKA.update(json.load(f))
        logger.info(
            "Attestatsiya: %d ta pedagogika savoli yuklandi", len(PEDAGOGIKA.get("savollar", []))
        )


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
    if PEDAGOGIKA.get("savollar"):
        buttons.append(
            [InlineKeyboardButton("\U0001F469‍\U0001F3EB O'qituvchilar uchun attestatsiya", callback_data="attest:menu")]
        )
    return InlineKeyboardMarkup(buttons)


def attest_menu_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton("\U0001F4D8 Pedagogika va psixologiya testi", callback_data="attest:pedagogika")],
        [InlineKeyboardButton("\U0001F4D7 Fan bo'yicha bilim testi", callback_data="attest:fan_list")],
        [InlineKeyboardButton("\U0001F3E0 Bosh menyu", callback_data="back:subjects")],
    ]
    return InlineKeyboardMarkup(buttons)


def attest_fan_list_keyboard() -> InlineKeyboardMarkup:
    buttons = []
    row = []
    for key, data in SUBJECTS.items():
        if not subject_has_tests(key):
            continue
        row.append(InlineKeyboardButton(data["nomi"], callback_data=f"test:subject:{key}"))
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([InlineKeyboardButton("⬅️ Orqaga", callback_data="attest:menu")])
    return InlineKeyboardMarkup(buttons)


def get_bolimlar(subject_key: str) -> list[str] | None:
    """Agar fan mavzularida 'bolim' maydoni bo'lsa, ularning ro'yxatini
    (takrorlanmas, paydo bo'lish tartibida) qaytaradi. Aks holda None."""
    data = SUBJECTS[subject_key]
    bolimlar: list[str] = []
    has_any = False
    for topic in data["mavzular"]:
        b = topic.get("bolim")
        if b:
            has_any = True
            if b not in bolimlar:
                bolimlar.append(b)
    return bolimlar if has_any else None


def subject_has_tests(subject_key: str) -> bool:
    data = SUBJECTS[subject_key]
    return any(topic.get("test") for topic in data["mavzular"])


def bolimlar_keyboard(subject_key: str) -> InlineKeyboardMarkup:
    bolimlar = get_bolimlar(subject_key) or []
    buttons = [
        [InlineKeyboardButton(b, callback_data=f"bolim:{subject_key}:{b}")]
        for b in bolimlar
    ]
    if subject_has_tests(subject_key):
        buttons.append(
            [InlineKeyboardButton("\U0001F4DD Fan testi (10 savol)", callback_data=f"test:subject:{subject_key}")]
        )
    buttons.append([InlineKeyboardButton("⬅️ Fanlarga qaytish", callback_data="back:subjects")])
    return InlineKeyboardMarkup(buttons)


def topics_keyboard(subject_key: str, bolim: str | None = None) -> InlineKeyboardMarkup:
    data = SUBJECTS[subject_key]
    buttons = []
    for i, topic in enumerate(data["mavzular"]):
        if bolim is not None and topic.get("bolim") != bolim:
            continue
        buttons.append(
            [InlineKeyboardButton(topic["sarlavha"], callback_data=f"topic:{subject_key}:{i}")]
        )
    if bolim is not None:
        buttons.append(
            [InlineKeyboardButton("⬅️ Bo'limlar", callback_data=f"subj:{subject_key}")]
        )
    if subject_has_tests(subject_key):
        buttons.append(
            [InlineKeyboardButton("\U0001F4DD Fan testi (10 savol)", callback_data=f"test:subject:{subject_key}")]
        )
    buttons.append([InlineKeyboardButton("\U0001F3E0 Fanlarga qaytish", callback_data="back:subjects")])
    return InlineKeyboardMarkup(buttons)


def topic_nav_keyboard(
    subject_key: str, idx: int, bolim: str | None = None, has_test: bool = False
) -> InlineKeyboardMarkup:
    back_cb = f"bolim:{subject_key}:{bolim}" if bolim else f"subj:{subject_key}"
    buttons = []
    if has_test:
        buttons.append(
            [InlineKeyboardButton("\U0001F4DD Shu mavzudan test", callback_data=f"test:topic:{subject_key}:{idx}")]
        )
    buttons.append([InlineKeyboardButton("⬅️ Mavzular ro'yxati", callback_data=back_cb)])
    buttons.append([InlineKeyboardButton("\U0001F3E0 Fanlarga qaytish", callback_data="back:subjects")])
    return InlineKeyboardMarkup(buttons)


# ----------------------------------------------------------------------
# Test (quiz) funksiyalari
# ----------------------------------------------------------------------


def quiz_question_keyboard(options: list[str]) -> InlineKeyboardMarkup:
    letters = "ABCD"
    buttons = [
        [InlineKeyboardButton(f"{letters[i]}) {opt}", callback_data=f"qz:ans:{i}")]
        for i, opt in enumerate(options)
    ]
    return InlineKeyboardMarkup(buttons)


async def render_quiz_question(query, context: ContextTypes.DEFAULT_TYPE) -> None:
    quiz = context.user_data["quiz"]
    idx = quiz["idx"]
    qs = quiz["questions"]
    q = qs[idx]
    text = (
        f"\U0001F4DD <b>{quiz['title']}</b>\n"
        f"Savol {idx + 1}/{len(qs)}\n\n"
        f"{q['savol']}"
    )
    await query.edit_message_text(
        text, parse_mode=ParseMode.HTML, reply_markup=quiz_question_keyboard(q["variantlar"])
    )


async def start_quiz(
    query, context: ContextTypes.DEFAULT_TYPE, questions: list[dict], title: str, return_cb: str
) -> None:
    if not questions:
        await query.edit_message_text(
            "Kechirasiz, bu uchun hozircha test savollari tayyor emas.",
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("⬅️ Orqaga", callback_data=return_cb)]]
            ),
        )
        return
    context.user_data["quiz"] = {
        "questions": questions,
        "idx": 0,
        "score": 0,
        "title": title,
        "return_cb": return_cb,
    }
    await render_quiz_question(query, context)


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


TELEGRAM_MAX_LEN = 4000  # xavfsizlik uchun 4096 dan biroz kam


def _split_text(text: str, limit: int = TELEGRAM_MAX_LEN) -> list[str]:
    """Matnni Telegram xabar uzunligi limitidan oshmaydigan bo'laklarga bo'ladi,
    imkon qadar bo'sh qatorlar (paragraf) chegarasidan bo'ladi."""
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    paragraphs = text.split("\n\n")
    current = ""
    for p in paragraphs:
        candidate = f"{current}\n\n{p}" if current else p
        if len(candidate) > limit:
            if current:
                chunks.append(current)
            # agar bitta paragraf o'zi ham limitdan katta bo'lsa, qattiq bo'lamiz
            if len(p) > limit:
                for i in range(0, len(p), limit):
                    chunks.append(p[i : i + limit])
                current = ""
            else:
                current = p
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


async def send_long_message(query, context: ContextTypes.DEFAULT_TYPE, text: str, reply_markup=None) -> None:
    """Uzun matnni bir nechta xabarga bo'lib yuboradi; tugmalar faqat oxirgi
    xabarda chiqadi. Qisqa matn bo'lsa, oddiy edit_message_text ishlatiladi."""
    chunks = _split_text(text)
    if len(chunks) == 1:
        await query.edit_message_text(chunks[0], parse_mode=ParseMode.HTML, reply_markup=reply_markup)
        return

    await query.edit_message_text(chunks[0], parse_mode=ParseMode.HTML)
    chat_id = query.message.chat_id
    for chunk in chunks[1:-1]:
        await context.bot.send_message(chat_id=chat_id, text=chunk, parse_mode=ParseMode.HTML)
    await context.bot.send_message(
        chat_id=chat_id, text=chunks[-1], parse_mode=ParseMode.HTML, reply_markup=reply_markup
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

    if data == "attest:menu":
        await query.edit_message_text(
            "\U0001F469‍\U0001F3EB <b>O'qituvchilar uchun attestatsiya</b>\n\n"
            "Qaysi testni ishlamoqchisiz?",
            parse_mode=ParseMode.HTML,
            reply_markup=attest_menu_keyboard(),
        )
        return

    if data == "attest:pedagogika":
        questions = list(PEDAGOGIKA.get("savollar", []))
        random.shuffle(questions)
        chosen = questions[:10]
        await start_quiz(
            query,
            context,
            chosen,
            title="Pedagogika va psixologiya testi",
            return_cb="attest:menu",
        )
        return

    if data == "attest:fan_list":
        await query.edit_message_text(
            "\U0001F4D7 <b>Fan bo'yicha bilim testi</b>\n\nFanni tanlang:",
            parse_mode=ParseMode.HTML,
            reply_markup=attest_fan_list_keyboard(),
        )
        return

    if data.startswith("subj:"):
        subject_key = data.split(":", 1)[1]
        subject = SUBJECTS.get(subject_key)
        if not subject:
            await query.edit_message_text("Fan topilmadi.")
            return
        bolimlar = get_bolimlar(subject_key)
        if bolimlar:
            await query.edit_message_text(
                f"\U0001F4DA <b>{subject['nomi']}</b>\n\nBo'limni tanlang:",
                parse_mode=ParseMode.HTML,
                reply_markup=bolimlar_keyboard(subject_key),
            )
        else:
            await query.edit_message_text(
                f"\U0001F4DA <b>{subject['nomi']}</b>\n\nMavzuni tanlang:",
                parse_mode=ParseMode.HTML,
                reply_markup=topics_keyboard(subject_key),
            )
        return

    if data.startswith("bolim:"):
        _, subject_key, bolim = data.split(":", 2)
        subject = SUBJECTS.get(subject_key)
        if not subject:
            await query.edit_message_text("Fan topilmadi.")
            return
        await query.edit_message_text(
            f"\U0001F4DA <b>{subject['nomi']} — {bolim}</b>\n\nMavzuni tanlang:",
            parse_mode=ParseMode.HTML,
            reply_markup=topics_keyboard(subject_key, bolim=bolim),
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
        bolim = topic.get("bolim")

        parts = [
            f"\U0001F4D8 <b>{subject['nomi']} — {topic['sarlavha']}</b>\n\n"
            f"<b>\U0001F9E0 Nazariya:</b>\n{topic['nazariya']}\n\n"
            f"<b>✏️ Amaliyot:</b>\n{topic['amaliyot']}"
        ]
        if topic.get("eslatma"):
            parts.append(f"<b>\U0001F4A1 Eslatma:</b>\n{topic['eslatma']}")

        full_text = "\n\n".join(parts)
        await send_long_message(
            query,
            context,
            full_text,
            reply_markup=topic_nav_keyboard(
                subject_key, idx, bolim=bolim, has_test=bool(topic.get("test"))
            ),
        )
        return

    if data.startswith("test:subject:"):
        subject_key = data.split(":", 2)[2]
        subject = SUBJECTS.get(subject_key)
        if not subject:
            await query.edit_message_text("Fan topilmadi.")
            return
        all_questions: list[dict] = []
        for topic in subject["mavzular"]:
            all_questions.extend(topic.get("test", []))
        random.shuffle(all_questions)
        chosen = all_questions[:10]
        await start_quiz(
            query,
            context,
            chosen,
            title=f"{subject['nomi']} — Fan testi",
            return_cb=f"subj:{subject_key}",
        )
        return

    if data.startswith("test:topic:"):
        _, _, subject_key, idx_str = data.split(":", 3)
        idx = int(idx_str)
        subject = SUBJECTS.get(subject_key)
        if not subject or idx >= len(subject["mavzular"]):
            await query.edit_message_text("Mavzu topilmadi.")
            return
        topic = subject["mavzular"][idx]
        questions = list(topic.get("test", []))
        random.shuffle(questions)
        await start_quiz(
            query,
            context,
            questions,
            title=f"{topic['sarlavha']} — Test",
            return_cb=f"topic:{subject_key}:{idx}",
        )
        return

    if data.startswith("qz:ans:"):
        quiz = context.user_data.get("quiz")
        if not quiz:
            await query.edit_message_text(
                "Test sessiyasi topilmadi. Iltimos, /start orqali qaytadan boshlang."
            )
            return
        selected = int(data.split(":", 2)[2])
        idx = quiz["idx"]
        q = quiz["questions"][idx]
        correct_idx = q["javob"]
        letters = "ABCD"
        if selected == correct_idx:
            quiz["score"] += 1
            feedback = "✅ To'g'ri!"
        else:
            correct_text = q["variantlar"][correct_idx]
            feedback = f"❌ Noto'g'ri.\nTo'g'ri javob: {letters[correct_idx]}) {correct_text}"
        quiz["idx"] += 1
        is_last = quiz["idx"] >= len(quiz["questions"])
        next_label = "\U0001F4CA Natijani ko'rish" if is_last else "➡️ Keyingi savol"
        text = f"{feedback}\n\n(Hozirgi natija: {quiz['score']}/{quiz['idx']})"
        await query.edit_message_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton(next_label, callback_data="qz:next")]]
            ),
        )
        return

    if data == "qz:next":
        quiz = context.user_data.get("quiz")
        if not quiz:
            await query.edit_message_text(
                "Test sessiyasi topilmadi. Iltimos, /start orqali qaytadan boshlang."
            )
            return
        if quiz["idx"] >= len(quiz["questions"]):
            score = quiz["score"]
            total = len(quiz["questions"])
            pct = round(100 * score / total) if total else 0
            text = (
                f"\U0001F3C1 <b>Test yakunlandi!</b>\n\n"
                f"Natija: {score}/{total} ({pct}%)"
            )
            return_cb = quiz["return_cb"]
            context.user_data.pop("quiz", None)
            await query.edit_message_text(
                text,
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup(
                    [
                        [InlineKeyboardButton("⬅️ Orqaga", callback_data=return_cb)],
                        [InlineKeyboardButton("\U0001F3E0 Fanlarga qaytish", callback_data="back:subjects")],
                    ]
                ),
            )
        else:
            await render_quiz_question(query, context)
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
    load_attestatsiya()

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
