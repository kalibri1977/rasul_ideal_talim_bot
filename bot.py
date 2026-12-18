"""
Attestatsiya Boti — o'qituvchilar uchun attestatsiya (malaka oshirish)
imtihoniga tayyorlov Telegram bot.

Ishlash tartibi:
  - /start bosilganda attestatsiya yo'nalishlari va har bir fandagi savollar soni chiqadi
  - Har qaysi tugma bosilsa, o'sha yo'nalishdan 10 ta tasodifiy savol bilan
    test boshlanadi (4 variantli, A/B/C/D)
  - To'liq imtihon simulyatsiyasida 35 ta fan + 15 ta pedagogika savoli beriladi
  - /stats — qaysi fandan nechta attestatsiya savoli borligini ko'rsatadi
  - Oddiy matn/savol yozilsa, AI (Claude) yordamida erkin javob beriladi
"""

import asyncio
import html
import json
import logging
import os
import random
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest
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

TELEGRAM_MAX_LEN = 4096

# ----------------------------------------------------------------------
# Yo'nalishlarni (fanlar + pedagogika) yuklash
# ----------------------------------------------------------------------

SUBJECTS: dict[str, dict] = {}


def _is_valid_question(q: object) -> bool:
    if not isinstance(q, dict):
        return False
    savol = q.get("savol")
    opts = q.get("variantlar")
    javob = q.get("javob")
    if not isinstance(savol, str) or not savol.strip():
        return False
    if not isinstance(opts, list) or len(opts) < 2:
        return False
    if any(not isinstance(o, str) or not o.strip() for o in opts):
        return False
    if not isinstance(javob, int) or javob < 0 or javob >= len(opts):
        return False
    return True


def load_subjects() -> None:
    """content/ va attestatsiya/ papkalaridagi 'savollar' maydoniga ega
    barcha .json fayllarni tekshirib yuklaydi."""
    SUBJECTS.clear()
    for folder in (CONTENT_DIR, ATTESTATSIYA_DIR):
        if not folder.exists():
            continue
        for file in sorted(folder.glob("*.json")):
            try:
                with open(file, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, json.JSONDecodeError) as exc:
                logger.warning("Fayl o'qilmadi (%s): %s", file, exc)
                continue

            raw_qs = data.get("savollar")
            if not isinstance(raw_qs, list):
                continue
            valid_qs = [q for q in raw_qs if _is_valid_question(q)]
            if not valid_qs:
                continue
            SUBJECTS[file.stem] = {
                "nomi": data.get("nomi") or file.stem,
                "savollar": valid_qs,
            }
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


def _ask_ai_sync(question: str) -> str:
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


async def ask_ai(question: str) -> str:
    return await asyncio.to_thread(_ask_ai_sync, question)


# ----------------------------------------------------------------------
# Menyular
# ----------------------------------------------------------------------


def welcome_text() -> str:
    total = sum(len(d["savollar"]) for d in SUBJECTS.values())
    return (
        "\U0001F469\u200D\U0001F3EB <b>Assalomu alaykum!</b>\n\n"
        "Men — o'qituvchilar attestatsiyasiga (malaka oshirish imtihoniga) "
        "tayyorlanishda yordam beruvchi botman.\n"
        f"Bazadagi barcha savollar faqat <b>attestatsiya darajasida</b> (jami: <b>{total}</b> ta).\n\n"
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
        count = len(data["savollar"])
        label = f"{data['nomi']} ({count})"
        row.append(InlineKeyboardButton(label, callback_data=f"test:subject:{key}"))
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append(
        [
            InlineKeyboardButton(
                "\U0001F3AF To'liq imtihon simulyatsiyasi (50 savol)",
                callback_data="exam:menu",
            )
        ]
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
        count = len(data["savollar"])
        label = f"{data['nomi']} ({count})"
        row.append(InlineKeyboardButton(label, callback_data=f"exam:subject:{key}"))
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
        welcome_text(), parse_mode=ParseMode.HTML, reply_markup=subjects_keyboard()
    )


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    lines = ["\U0001F4CA <b>Attestatsiya savollari bazasi:</b>\n"]
    total = 0
    for data in sorted(SUBJECTS.values(), key=lambda x: len(x["savollar"]), reverse=True):
        cnt = len(data["savollar"])
        total += cnt
        lines.append(f"• {html.escape(data['nomi'])}: <b>{cnt}</b> ta savol")
    lines.append(f"\n<b>Jami:</b> {total} ta attestatsiya darajasidagi savol")
    await update.message.reply_text("\n".join(lines), parse_mode=ParseMode.HTML)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "\U0001F4D6 <b>Qanday foydalanish:</b>\n\n"
        "/start — yo'nalishlar ro'yxatini ko'rsatadi\n"
        "/test — yo'nalishlar ro'yxatini qayta chiqaradi\n"
        "/stats — qaysi fandan nechta savol borligini ko'rsatadi\n\n"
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

OPTION_LETTERS = "ABCDEFGHIJ"


def quiz_question_keyboard(
    num_options: int, selected: int | None, idx: int, total: int
) -> InlineKeyboardMarkup:
    """Ixcham A/B/C/D tugmalarini yasaydi (tanlangan javob ✅ bilan belgilanadi).
    Variantlar matni xabar ichida to'liq ko'rsatiladi — tugmada kesilib qolmaydi."""
    option_row = []
    for i in range(num_options):
        mark = "✅ " if selected == i else ""
        option_row.append(
            InlineKeyboardButton(f"{mark}{OPTION_LETTERS[i]}", callback_data=f"qz:select:{i}")
        )
    buttons = [option_row]

    nav_row = []
    if idx > 0:
        nav_row.append(InlineKeyboardButton("⬅️ Oldingi", callback_data="qz:prev"))
    if idx < total - 1:
        nav_row.append(InlineKeyboardButton("Keyingi ➡️", callback_data="qz:next"))
    if nav_row:
        buttons.append(nav_row)

    buttons.append([InlineKeyboardButton("\U0001F3C1 Testni yakunlash", callback_data="qz:finish")])
    return InlineKeyboardMarkup(buttons)


async def _safe_edit(query, text: str, reply_markup: InlineKeyboardMarkup | None = None) -> None:
    try:
        await query.edit_message_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=reply_markup,
        )
    except BadRequest as exc:
        if "message is not modified" in str(exc).lower():
            return
        raise


async def render_quiz_question(query, context: ContextTypes.DEFAULT_TYPE) -> None:
    quiz = context.user_data["quiz"]
    idx = quiz["idx"]
    qs = quiz["questions"]
    q = qs[idx]
    answered = sum(1 for a in quiz["answers"] if a is not None)
    selected = quiz["answers"][idx]

    header = (
        f"\U0001F4DD <b>{html.escape(quiz['title'], quote=False)}</b>"
        f"{html.escape(quiz.get('note', ''), quote=False)}\n"
        f"Savol {idx + 1}/{len(qs)}  (javob berilgan: {answered}/{len(qs)})\n\n"
    )
    opts_lines = []
    for i, opt in enumerate(q["variantlar"]):
        prefix = "✅ " if selected == i else ""
        opts_lines.append(
            f"{prefix}<b>{OPTION_LETTERS[i]})</b> {html.escape(opt, quote=False)}"
        )
    options_block = "\n\n" + "\n".join(opts_lines)

    savol_escaped = html.escape(q["savol"], quote=False)
    max_savol_len = TELEGRAM_MAX_LEN - len(header) - len(options_block) - 10
    if len(savol_escaped) > max_savol_len > 50:
        savol_escaped = savol_escaped[: max_savol_len - 3] + "..."

    text = f"{header}{savol_escaped}{options_block}"
    if len(text) > TELEGRAM_MAX_LEN:
        text = text[: TELEGRAM_MAX_LEN - 3] + "..."

    await _safe_edit(
        query,
        text,
        reply_markup=quiz_question_keyboard(len(q["variantlar"]), selected, idx, len(qs)),
    )


async def start_quiz(
    query,
    context: ContextTypes.DEFAULT_TYPE,
    questions: list[dict],
    title: str,
    return_cb: str,
    restart_cb: str | None = None,
    note: str = "",
) -> None:
    if not questions:
        await _safe_edit(
            query,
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
        "note": note,
        "return_cb": return_cb,
        "restart_cb": restart_cb or return_cb,
    }
    await render_quiz_question(query, context)


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    data = query.data or ""

    if data == "back:subjects":
        await _safe_edit(query, welcome_text(), reply_markup=subjects_keyboard())
        return

    if data.startswith("test:subject:"):
        subject_key = data.split(":", 2)[2]
        subject = SUBJECTS.get(subject_key)
        if not subject:
            await _safe_edit(query, "Yo'nalish topilmadi.")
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
        await _safe_edit(query, EXAM_MENU_TEXT, reply_markup=exam_subjects_keyboard())
        return

    if data.startswith("exam:subject:"):
        subject_key = data.split(":", 2)[2]
        subject = SUBJECTS.get(subject_key)
        pedagogika = SUBJECTS.get(PEDAGOGIKA_KEY)
        if not subject:
            await _safe_edit(query, "Yo'nalish topilmadi.")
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
            title=f"{subject['nomi']} — to'liq imtihon simulyatsiyasi",
            note=note,
            return_cb="back:subjects",
            restart_cb=data,
        )
        return

    if data.startswith("qz:select:"):
        quiz = context.user_data.get("quiz")
        if not quiz:
            await _safe_edit(
                query, "Test sessiyasi topilmadi. Iltimos, /start orqali qaytadan boshlang."
            )
            return
        selected = int(data.split(":", 2)[2])
        idx = quiz["idx"]
        quiz["answers"][idx] = selected
        if idx < len(quiz["questions"]) - 1:
            quiz["idx"] += 1
        await render_quiz_question(query, context)
        return

    if data == "qz:prev":
        quiz = context.user_data.get("quiz")
        if not quiz:
            await _safe_edit(
                query, "Test sessiyasi topilmadi. Iltimos, /start orqali qaytadan boshlang."
            )
            return
        quiz["idx"] = max(0, quiz["idx"] - 1)
        await render_quiz_question(query, context)
        return

    if data == "qz:next":
        quiz = context.user_data.get("quiz")
        if not quiz:
            await _safe_edit(
                query, "Test sessiyasi topilmadi. Iltimos, /start orqali qaytadan boshlang."
            )
            return
        quiz["idx"] = min(len(quiz["questions"]) - 1, quiz["idx"] + 1)
        await render_quiz_question(query, context)
        return

    if data == "qz:finish":
        quiz = context.user_data.get("quiz")
        if not quiz:
            await _safe_edit(
                query, "Test sessiyasi topilmadi. Iltimos, /start orqali qaytadan boshlang."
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
        await _safe_edit(
            query,
            text,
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
    if len(answer) <= TELEGRAM_MAX_LEN:
        await thinking.edit_text(answer)
    else:
        await thinking.edit_text(answer[:TELEGRAM_MAX_LEN])
        for i in range(TELEGRAM_MAX_LEN, len(answer), TELEGRAM_MAX_LEN):
            await update.message.reply_text(answer[i : i + TELEGRAM_MAX_LEN])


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
    app.add_handler(CommandHandler("stats", stats_command))
    app.add_handler(CommandHandler("savollar", stats_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("yordam", help_command))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, free_text_handler))

    logger.info("Bot ishga tushdi...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
