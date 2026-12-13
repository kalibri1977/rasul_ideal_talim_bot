"""
Attestatsiya Boti — o'qituvchilar uchun attestatsiya (malaka oshirish)
imtihoniga tayyorlov Telegram bot.

Ishlash tartibi:
  - /start bosilganda yo'nalishlar ro'yxati chiqadi: Pedagogika-psixologiya
    va fanlar (Matematika, Fizika, Kimyo va h.k.)
  - Har qaysi tugma bosilsa, o'sha yo'nalishdan 10 ta tasodifiy savol bilan
    test boshlanadi (4 variantli, A/B/C/D)
  - Javob berilgach to'g'ri/noto'g'ri ko'rsatiladi, oxirida umumiy natija chiqadi
  - Oddiy matn/savol yozilsa, AI (Claude) yordamida erkin javob beriladi

Ishga tushirish:
  1) requirements.txt dagi kutubxonalarni o'rnating
  2) .env faylida TELEGRAM_BOT_TOKEN va ANTHROPIC_API_KEY ni kiriting
  3) python bot.py

Batafsil: README.md faylini o'qing.
"""

import html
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

QUIZ_LENGTH = 10  # oddiy (tezkor) test necha savoldan iborat bo'lishi

PEDAGOGIKA_KEY = "pedagogika"  # attestatsiya/pedagogika.json fayli kaliti
EXAM_SUBJECT_COUNT = 35  # to'liq imtihon simulyatsiyasida fandan necha savol
EXAM_PEDAGOGIKA_COUNT = 15  # to'liq imtihon simulyatsiyasida pedagogikadan necha savol

# ----------------------------------------------------------------------
# Yo'nalishlarni (fanlar + pedagogika) yuklash
# ----------------------------------------------------------------------

SUBJECTS: dict[str, dict] = {}


def load_subjects() -> None:
    """content/ va attestatsiya/ papkalaridagi 'savollar' maydoniga ega
    barcha .json fayllarni yuklaydi."""
    SUBJECTS.clear()
    for folder in (CONTENT_DIR, ATTESTATSIYA_DIR):
        if not folder.exists():
            continue
        for file in sorted(folder.glob("*.json")):
            with open(file, encoding="utf-8") as f:
                data = json.load(f)
            if not data.get("savollar"):
                continue
            SUBJECTS[file.stem] = data
    logger.info("Yuklandi: %d ta yo'nalish (%s)", len(SUBJECTS), ", ".join(SUBJECTS))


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
    "Sen o'qituvchilar uchun attestatsiya (malaka oshirish) imtihoniga "
    "tayyorlanishda yordam beruvchi yordamchisan. Savollarga o'zbek tilida, "
    "aniq, professional va tushunarli tarzda javob ber — pedagogika, "
    "psixologiya yoki o'qituvchi o'z faniga oid bo'lsin. Javobing juda uzun "
    "bo'lmasin (400-500 so'zdan oshmasin), lekin to'liq va foydali bo'lsin."
)


async def ask_ai(question: str) -> str:
    client = get_ai_client()
    if client is None:
        return (
            "Kechirasiz, AI javob xizmati hozircha sozlanmagan "
            "(ANTHROPIC_API_KEY kiritilmagan). Iltimos, /start orqali "
            "test yo'nalishlarini tanlab ko'ring, yoki botni sozlagan odamga murojaat qiling."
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
# Menyular
# ----------------------------------------------------------------------

WELCOME_TEXT = (
    "\U0001F469‍\U0001F3EB <b>Assalomu alaykum!</b>\n\n"
    "Men — o'qituvchilar attestatsiyasiga (malaka oshirish imtihoniga) "
    "tayyorlanishda yordam beruvchi botman.\n\n"
    "✅ Pedagogika-psixologiya yoki fan bo'yicha tezkor test tanlang — har "
    f"safar {QUIZ_LENGTH} ta tasodifiy savol bilan bilimingizni sinab ko'rasiz\n"
    "✅ Yoki \U0001F3AF <b>To'liq imtihon simulyatsiyasi</b>ni tanlang — "
    f"haqiqiy attestatsiya imtihoniga o'xshab {EXAM_SUBJECT_COUNT} ta fan "
    f"savoli + {EXAM_PEDAGOGIKA_COUNT} ta pedagogika-psixologiya savoli "
    f"({EXAM_SUBJECT_COUNT + EXAM_PEDAGOGIKA_COUNT} ta savol) bilan sinaladi\n"
    "✅ Yoki menga to'g'ridan-to'g'ri savol yozing — AI yordamida javob beraman\n\n"
    "Boshlash uchun pastdagi yo'nalishlardan birini tanlang \U0001F447"
)


def subjects_keyboard() -> InlineKeyboardMarkup:
    buttons = []
    row = []
    for key, data in SUBJECTS.items():
        row.append(InlineKeyboardButton(data["nomi"], callback_data=f"test:subject:{key}"))
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append(
        [InlineKeyboardButton("\U0001F3AF To'liq imtihon simulyatsiyasi (50 savol)", callback_data="exam:menu")]
    )
    return InlineKeyboardMarkup(buttons)


def exam_subjects_keyboard() -> InlineKeyboardMarkup:
    """Pedagogikadan tashqari barcha fanlarni ro'yxatlaydi — har biri
    to'liq imtihon simulyatsiyasini (35 fan + 15 pedagogika) boshlaydi."""
    buttons = []
    row = []
    for key, data in SUBJECTS.items():
        if key == PEDAGOGIKA_KEY:
            continue
        row.append(InlineKeyboardButton(data["nomi"], callback_data=f"exam:subject:{key}"))
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([InlineKeyboardButton("⬅️ Orqaga", callback_data="back:subjects")])
    return InlineKeyboardMarkup(buttons)


EXAM_MENU_TEXT = (
    "\U0001F3AF <b>To'liq imtihon simulyatsiyasi</b>\n\n"
    f"Fan tanlang — {EXAM_SUBJECT_COUNT} ta shu fandan + {EXAM_PEDAGOGIKA_COUNT} ta "
    "pedagogika-psixologiyadan bo'lgan savollar bilan, haqiqiy attestatsiya "
    f"imtihoniga o'xshash to'liq test ({EXAM_SUBJECT_COUNT + EXAM_PEDAGOGIKA_COUNT} savol) boshlanadi."
)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        WELCOME_TEXT, parse_mode=ParseMode.HTML, reply_markup=subjects_keyboard()
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "\U0001F4D6 <b>Qanday foydalanish:</b>\n\n"
        "/start — yo'nalishlar ro'yxatini ko'rsatadi\n"
        "/test — yo'nalishlar ro'yxatini qayta chiqaradi\n\n"
        f"Fan yoki pedagogika tugmasini bossangiz — {QUIZ_LENGTH} ta tasodifiy "
        "savoldan iborat tezkor test boshlanadi.\n"
        "\U0001F3AF \"To'liq imtihon simulyatsiyasi\" tugmasini bossangiz — fan "
        f"tanlaganingizdan so'ng {EXAM_SUBJECT_COUNT} ta fan savoli + "
        f"{EXAM_PEDAGOGIKA_COUNT} ta pedagogika-psixologiya savolidan iborat "
        "to'liq (50 savollik) imtihon boshlanadi — xuddi haqiqiy attestatsiya "
        "imtihonidagidek.\n\n"
        "Shuningdek, menga oddiy xabar sifatida har qanday pedagogika yoki "
        "fan bo'yicha savol yozishingiz mumkin — masalan: "
        "<i>\"Formativ baholash nima?\"</i>",
        parse_mode=ParseMode.HTML,
    )


# ----------------------------------------------------------------------
# Test (quiz) funksiyalari
# ----------------------------------------------------------------------


def quiz_question_keyboard(options: list[str], selected: int | None, idx: int, total: int) -> InlineKeyboardMarkup:
    """Savol variantlari + tanlangan javobni ✅ bilan belgilaydi (javob to'g'ri/noto'g'ri
    ko'rsatilmaydi — faqat tanlangani qayd etiladi). Pastda oldingi/keyingi savolga o'tish
    va testni yakunlash tugmalari joylashadi."""
    letters = "ABCDEFGHIJ"
    buttons = []
    for i, opt in enumerate(options):
        mark = "✅ " if selected == i else ""
        buttons.append([InlineKeyboardButton(f"{mark}{letters[i]}) {opt}", callback_data=f"qz:select:{i}")])

    nav_row = []
    if idx > 0:
        nav_row.append(InlineKeyboardButton("⬅️ Oldingi", callback_data="qz:prev"))
    if idx < total - 1:
        nav_row.append(InlineKeyboardButton("Keyingi ➡️", callback_data="qz:next"))
    if nav_row:
        buttons.append(nav_row)

    buttons.append([InlineKeyboardButton("\U0001F3C1 Testni yakunlash", callback_data="qz:finish")])
    return InlineKeyboardMarkup(buttons)


async def render_quiz_question(query, context: ContextTypes.DEFAULT_TYPE) -> None:
    quiz = context.user_data["quiz"]
    idx = quiz["idx"]
    qs = quiz["questions"]
    q = qs[idx]
    answered = sum(1 for a in quiz["answers"] if a is not None)
    text = (
        f"\U0001F4DD <b>{quiz['title']}</b>\n"
        f"Savol {idx + 1}/{len(qs)}  (javob berilgan: {answered}/{len(qs)})\n\n"
        f"{html.escape(q['savol'], quote=False)}"
    )
    await query.edit_message_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=quiz_question_keyboard(q["variantlar"], quiz["answers"][idx], idx, len(qs)),
    )


async def start_quiz(
    query,
    context: ContextTypes.DEFAULT_TYPE,
    questions: list[dict],
    title: str,
    return_cb: str,
    restart_cb: str | None = None,
) -> None:
    if not questions:
        await query.edit_message_text(
            "Kechirasiz, bu yo'nalish uchun hozircha test savollari tayyor emas.",
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("⬅️ Orqaga", callback_data=return_cb)]]
            ),
        )
        return
    context.user_data["quiz"] = {
        "questions": questions,
        "answers": [None] * len(questions),
        "idx": 0,
        "title": title,
        "return_cb": return_cb,
        "restart_cb": restart_cb or return_cb,
    }
    await render_quiz_question(query, context)


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    data = query.data

    if data == "back:subjects":
        await query.edit_message_text(
            WELCOME_TEXT, parse_mode=ParseMode.HTML, reply_markup=subjects_keyboard()
        )
        return

    if data.startswith("test:subject:"):
        subject_key = data.split(":", 2)[2]
        subject = SUBJECTS.get(subject_key)
        if not subject:
            await query.edit_message_text("Yo'nalish topilmadi.")
            return
        all_questions = list(subject.get("savollar", []))
        random.shuffle(all_questions)
        chosen = all_questions[:QUIZ_LENGTH]
        await start_quiz(
            query,
            context,
            chosen,
            title=f"{subject['nomi']} — test",
            return_cb="back:subjects",
            restart_cb=data,
        )
        return

    if data == "exam:menu":
        await query.edit_message_text(
            EXAM_MENU_TEXT, parse_mode=ParseMode.HTML, reply_markup=exam_subjects_keyboard()
        )
        return

    if data.startswith("exam:subject:"):
        subject_key = data.split(":", 2)[2]
        subject = SUBJECTS.get(subject_key)
        pedagogika = SUBJECTS.get(PEDAGOGIKA_KEY)
        if not subject:
            await query.edit_message_text("Yo'nalish topilmadi.")
            return
        # Haqiqiy attestatsiya imtihoniga o'xshab, savollar ARALASHTIRILMAYDI — baza
        # ichidagi tabiiy tartibda (1-dan boshlab) ketma-ket beriladi.
        subj_questions = list(subject.get("savollar", []))
        subj_part = subj_questions[:EXAM_SUBJECT_COUNT]

        ped_part = []
        if pedagogika:
            ped_questions = list(pedagogika.get("savollar", []))
            ped_part = ped_questions[:EXAM_PEDAGOGIKA_COUNT]

        combined = subj_part + ped_part
        note = ""
        if len(subj_part) < EXAM_SUBJECT_COUNT or len(ped_part) < EXAM_PEDAGOGIKA_COUNT:
            note = (
                f"\n\n⚠️ Diqqat: savollar bazasi hali to'liq emas — jami "
                f"{len(combined)} ta savol bilan davom etilmoqda."
            )
        await start_quiz(
            query,
            context,
            combined,
            title=f"{subject['nomi']} — to'liq imtihon simulyatsiyasi{note}",
            return_cb="back:subjects",
            restart_cb=data,
        )
        return

    if data.startswith("qz:select:"):
        quiz = context.user_data.get("quiz")
        if not quiz:
            await query.edit_message_text(
                "Test sessiyasi topilmadi. Iltimos, /start orqali qaytadan boshlang."
            )
            return
        selected = int(data.split(":", 2)[2])
        idx = quiz["idx"]
        quiz["answers"][idx] = selected
        # Javobni darhol to'g'ri/noto'g'ri deb ko'rsatmaymiz — faqat belgilaymiz va
        # (oxirgi savol bo'lmasa) keyingisiga o'tamiz, xohlasa foydalanuvchi "Oldingi"
        # tugmasi orqali qaytib javobini qayta ko'rib chiqishi mumkin.
        if idx < len(quiz["questions"]) - 1:
            quiz["idx"] += 1
        await render_quiz_question(query, context)
        return

    if data == "qz:prev":
        quiz = context.user_data.get("quiz")
        if not quiz:
            await query.edit_message_text(
                "Test sessiyasi topilmadi. Iltimos, /start orqali qaytadan boshlang."
            )
            return
        quiz["idx"] = max(0, quiz["idx"] - 1)
        await render_quiz_question(query, context)
        return

    if data == "qz:next":
        quiz = context.user_data.get("quiz")
        if not quiz:
            await query.edit_message_text(
                "Test sessiyasi topilmadi. Iltimos, /start orqali qaytadan boshlang."
            )
            return
        quiz["idx"] = min(len(quiz["questions"]) - 1, quiz["idx"] + 1)
        await render_quiz_question(query, context)
        return

    if data == "qz:finish":
        quiz = context.user_data.get("quiz")
        if not quiz:
            await query.edit_message_text(
                "Test sessiyasi topilmadi. Iltimos, /start orqali qaytadan boshlang."
            )
            return
        qs = quiz["questions"]
        answers = quiz["answers"]
        score = sum(1 for i, q in enumerate(qs) if answers[i] == q["javob"])
        unanswered = sum(1 for a in answers if a is None)
        total = len(qs)
        pct = round(100 * score / total) if total else 0
        text = (
            f"\U0001F3C1 <b>Test yakunlandi!</b>\n\n"
            f"Natija: {score}/{total} ({pct}%)"
        )
        if unanswered:
            text += f"\nJavob berilmagan savollar: {unanswered} ta (noto'g'ri deb hisoblandi)"
        return_cb = quiz["return_cb"]
        restart_cb = quiz["restart_cb"]
        context.user_data.pop("quiz", None)
        await query.edit_message_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("\U0001F504 Qayta urinish", callback_data=restart_cb)],
                    [InlineKeyboardButton("⬅️ Orqaga", callback_data=return_cb)],
                ]
            ),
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
    app.add_handler(CommandHandler("test", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("yordam", help_command))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, free_text_handler))

    logger.info("Bot ishga tushdi...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()

