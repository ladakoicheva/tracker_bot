import os
import html
import asyncio
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from dotenv import load_dotenv

load_dotenv()

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    Message,
    CallbackQuery,
    InputMediaPhoto,
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    BufferedInputFile,
)
from apscheduler.schedulers.asyncio import AsyncIOScheduler

import db
import ai_service
import charts
import pdf_report

BOT_TOKEN = os.getenv("BOT_TOKEN")
TIMEZONE_STR = os.getenv("TIMEZONE", "Europe/Kyiv")
DAILY_REPORT_TIME = os.getenv("DAILY_REPORT_TIME", "21:00")

LOCAL_TZ = ZoneInfo(TIMEZONE_STR)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

router = Router()


def get_owner_id() -> int:
    value = os.getenv("OWNER_TELEGRAM_ID", "")
    if not value.isascii() or not value.isdigit() or int(value) <= 0:
        raise ValueError("OWNER_TELEGRAM_ID must be a positive numeric Telegram user ID")
    return int(value)


async def require_owner(message: Message) -> bool:
    if message.from_user and message.from_user.id == get_owner_id():
        return True
    await message.answer("❌ Ви не можете виконати цю дію.", reply_markup=get_main_keyboard())
    return False


def get_main_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[

            [KeyboardButton(text="▶️ Старт / Продовжити"), KeyboardButton(text="☕ Пауза")],
            [KeyboardButton(text="📋 Підсумок дня"), KeyboardButton(text="📈 Аналітика")],
        ],
        resize_keyboard=True,
    )


def get_analytics_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="1 день", callback_data="analytics_1"),
                InlineKeyboardButton(text="7 днів", callback_data="analytics_7"),
                InlineKeyboardButton(text="14 днів", callback_data="analytics_14"),
            ],
            [
                InlineKeyboardButton(text="📅 З 1-го по сьогодні", callback_data="analytics_month_current"),
                InlineKeyboardButton(text="📂 Минулі місяці", callback_data="analytics_archive"),
            ],
        ]
    )


def get_month_work_minutes(user_id: int, now: datetime) -> int:
    start_date = now.replace(day=1).strftime("%Y-%m-%d")
    end_date = now.strftime("%Y-%m-%d")
    tasks = db.get_tasks_for_period(user_id, start_date, end_date)
    return sum(t["duration_min"] for t in tasks if not t["is_break"])


@router.message(CommandStart())
async def cmd_start(message: Message):
    if not message.from_user or message.from_user.id != get_owner_id():
        await message.answer(
            "👋 Ви можете переглядати підсумок дня та аналітику @Egor123komp. "
            "Додавати записи й керувати таймером може лише власник.",
            reply_markup=get_main_keyboard(),
        )
        return
    await message.answer(
        "👋 Привіт! Я твій бот для обліку робочого часу за допомогою голосових повідомлень.\n\n"
        "1. Натисни <b>«▶️ Старт / Продовжити»</b>, щоб почати облік часу.\n"
        "2. Надсилай <b>голосові повідомлення</b> після кожної задачі.\n"
        "3. Бот автоматично зафіксує тривалість, створить короткий опис за допомогою ШІ та побудує звіти.",
        reply_markup=get_main_keyboard(),
        parse_mode="HTML",
    )


@router.message(F.text == "▶️ Старт / Продовжити")
async def handle_start_work(message: Message):
    if not await require_owner(message):
        return
    user_id = message.from_user.id
    now = datetime.now(LOCAL_TZ)

    db.set_user_state(user_id, now.isoformat(), 1)
    await message.answer(
        f"▶️ Таймер запущено! Відлік пішов від {now.strftime('%H:%M')}.\n"
        "Надсилай голосове повідомлення після завершення задачі.",
        reply_markup=get_main_keyboard(),
    )


@router.message(F.text == "☕ Пауза")
async def handle_pause_work(message: Message):
    if not await require_owner(message):
        return
    user_id = message.from_user.id
    now = datetime.now(LOCAL_TZ)

    db.set_user_state(user_id, now.isoformat(), 0)
    await message.answer(
        f"☕ Робочий час призупинено о {now.strftime('%H:%M')}.\n"
        "Коли повернешся до роботи, натисни «▶️ Старт / Продовжити».",
        reply_markup=get_main_keyboard(),
    )


@router.message(F.text == "📋 Підсумок дня")
async def handle_daily_summary(message: Message):
    user_id = get_owner_id()
    now = datetime.now(LOCAL_TZ)
    work_date = now.strftime("%Y-%m-%d")

    tasks = db.get_tasks_for_date(user_id, work_date)
    month_work_min = get_month_work_minutes(user_id, now)
    if not tasks:
        await message.answer(
            "📅 За сьогодні поки немає записів про виконані задачі.\n"
            f"📆 Відпрацьовано за місяць: {pdf_report.fmt_duration(month_work_min)}",
            reply_markup=get_main_keyboard(),
        )
        return

    total_work_min = sum(t["duration_min"] for t in tasks if not t["is_break"])
    total_break_min = sum(t["duration_min"] for t in tasks if t["is_break"])
    task_count = len([t for t in tasks if not t["is_break"]])

    summary_text = (
        f"📋 <b>Підсумок дня ({work_date})</b>\n\n"
        f"⏱️ Відпрацьовано: <b>{pdf_report.fmt_duration(total_work_min)}</b>\n"
        f"📊 Задач виконано: <b>{task_count}</b>\n"
        f"☕ Перерви: <b>{pdf_report.fmt_duration(total_break_min)}</b>\n"
        f"📆 Відпрацьовано за місяць: <b>{pdf_report.fmt_duration(month_work_min)}</b>\n\n"
        "📄 Генерую PDF-звіт..."
    )
    await message.answer(summary_text, parse_mode="HTML")

    pdf_bytes = await asyncio.to_thread(pdf_report.build_daily_pdf, tasks, work_date)
    document = BufferedInputFile(pdf_bytes, filename=f"report_{work_date}.pdf")
    await message.answer_document(document, caption=f"📊 Детальний PDF-звіт за {work_date}")


@router.message(F.text == "📈 Аналітика")
async def handle_analytics_menu(message: Message):
    user_id = get_owner_id()
    now = datetime.now(LOCAL_TZ)
    end_date = now.strftime("%Y-%m-%d")
    start_date = now.replace(day=1).strftime("%Y-%m-%d")

    tasks = db.get_tasks_for_period(user_id, start_date, end_date)
    chart_buf = await asyncio.to_thread(charts.build_period_chart, tasks, start_date, end_date)
    photo = BufferedInputFile(chart_buf.read(), filename="analytics.png")

    await message.answer_photo(
        photo=photo,
        caption=f"📈 Аналітика роботи з {start_date} по {end_date}\nВиберіть період:",
        reply_markup=get_analytics_keyboard(),
    )


@router.callback_query(F.data.startswith("analytics_"))
async def handle_analytics_callback(callback: CallbackQuery):
    user_id = get_owner_id()
    now = datetime.now(LOCAL_TZ)
    end_date = now.strftime("%Y-%m-%d")
    data = callback.data

    if data == "analytics_1":
        start_date = end_date
    elif data == "analytics_7":
        start_date = (now - timedelta(days=6)).strftime("%Y-%m-%d")
    elif data == "analytics_14":
        start_date = (now - timedelta(days=13)).strftime("%Y-%m-%d")
    elif data in ("analytics_month_current", "analytics_back"):
        start_date = now.replace(day=1).strftime("%Y-%m-%d")
    elif data == "analytics_archive":
        months = db.get_available_months(user_id)
        if not months:
            await callback.answer("Архів минулих місяців порожній.", show_alert=True)
            return

        inline_kb = [
            [InlineKeyboardButton(text=f"📂 {m}", callback_data=f"archive_month_{m}")]
            for m in months
        ]
        inline_kb.append([InlineKeyboardButton(text="« Назад", callback_data="analytics_back")])

        await callback.message.edit_caption(
            caption="📂 Виберіть минулий місяць для перегляду аналітики:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=inline_kb),
        )
        await callback.answer()
        return
    else:
        await callback.answer()
        return

    tasks = db.get_tasks_for_period(user_id, start_date, end_date)
    chart_buf = await asyncio.to_thread(charts.build_period_chart, tasks, start_date, end_date)
    photo = BufferedInputFile(chart_buf.read(), filename="analytics.png")

    await callback.message.edit_media(
        media=InputMediaPhoto(media=photo, caption=f"📈 Аналітика з {start_date} по {end_date}"),
        reply_markup=get_analytics_keyboard(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("archive_month_"))
async def handle_archive_month_callback(callback: CallbackQuery):
    user_id = get_owner_id()
    month_str = callback.data.replace("archive_month_", "")

    year, month = map(int, month_str.split("-"))
    start_date = f"{year:04d}-{month:02d}-01"

    if month == 12:
        next_month_start = datetime(year + 1, 1, 1, tzinfo=LOCAL_TZ)
    else:
        next_month_start = datetime(year, month + 1, 1, tzinfo=LOCAL_TZ)
    end_date = (next_month_start - timedelta(days=1)).strftime("%Y-%m-%d")

    tasks = db.get_tasks_for_period(user_id, start_date, end_date)
    chart_buf = await asyncio.to_thread(charts.build_period_chart, tasks, start_date, end_date)
    photo = BufferedInputFile(chart_buf.read(), filename="analytics_archive.png")

    await callback.message.edit_media(
        media=InputMediaPhoto(media=photo, caption=f"📂 Архів за місяць {month_str}"),
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="« До вибору місяців", callback_data="analytics_archive")]
            ]
        ),
    )
    await callback.answer()


@router.message(Command("analytics"))
async def cmd_analytics_n(message: Message):
    user_id = get_owner_id()
    args = message.text.split()
    n_days = 7
    if len(args) > 1 and args[1].isdigit():
        n_days = max(1, min(31, int(args[1])))

    now = datetime.now(LOCAL_TZ)
    end_date = now.strftime("%Y-%m-%d")
    start_date = (now - timedelta(days=n_days - 1)).strftime("%Y-%m-%d")

    tasks = db.get_tasks_for_period(user_id, start_date, end_date)
    chart_buf = await asyncio.to_thread(charts.build_period_chart, tasks, start_date, end_date)
    photo = BufferedInputFile(chart_buf.read(), filename="analytics.png")

    await message.answer_photo(
        photo=photo,
        caption=f"📈 Аналітика за період: {n_days} дн. ({start_date} – {end_date})",
        reply_markup=get_analytics_keyboard(),
    )


@router.message(F.voice)
async def handle_voice_message(message: Message):
    if not await require_owner(message):
        return
    user_id = message.from_user.id
    now = message.date.astimezone(LOCAL_TZ)
    work_date = now.strftime("%Y-%m-%d")

    state = db.get_user_state(user_id)
    if not state or not state["is_active"] or not state["last_event_time"]:
        db.set_user_state(user_id, now.isoformat(), 1)
        await message.answer(
            "⚠️ Таймер не був запущений або був на паузі. Я зафіксував старт нового відліку з цього голосового, але попередня задача не врахована.",
            reply_markup=get_main_keyboard(),
        )
        return

    last_dt = datetime.fromisoformat(state["last_event_time"])
    if last_dt.tzinfo is None:
        last_dt = last_dt.replace(tzinfo=LOCAL_TZ)
    else:
        last_dt = last_dt.astimezone(LOCAL_TZ)

    if last_dt.strftime("%Y-%m-%d") != work_date:
        db.set_user_state(user_id, now.isoformat(), 1)
        await message.answer(
            "⚠️ Остання відмітка була в інший день. Таймер перезапущено з поточного голосового.",
            reply_markup=get_main_keyboard(),
        )
        return

    duration_min = max(1, round((now - last_dt).total_seconds() / 60))
    start_time_str = last_dt.strftime("%H:%M")
    end_time_str = now.strftime("%H:%M")

    file_info = await message.bot.get_file(message.voice.file_id)
    downloaded_file = await message.bot.download_file(file_info.file_path)
    audio_bytes = downloaded_file.read() if hasattr(downloaded_file, "read") else downloaded_file

    try:
        ai_res = await ai_service.process_voice(audio_bytes)
    except ai_service.VoiceLanguageError as e:
        await message.answer(f"⚠️ {html.escape(str(e))}", reply_markup=get_main_keyboard())
        return
    except Exception as e:
        logger.error(f"AI processing error: {e}")
        await message.answer("❌ Помилка під час обробки голосового повідомлення нейромережею. Спробуй ще раз.")
        return

    title = ai_res["title"]
    raw_text = ai_res["raw_text"]
    is_break = 1 if ai_res["is_break"] else 0

    db.add_task(
        user_id=user_id,
        work_date=work_date,
        start_time=start_time_str,
        end_time=end_time_str,
        duration_min=duration_min,
        title=title,
        raw_text=raw_text,
        is_break=is_break,
    )
    db.set_user_state(user_id, now.isoformat(), 1)

    type_label = "☕ Перерва" if is_break else "🎯 Задача"
    card_text = (
        f"{type_label}: <b>{html.escape(title)}</b>\n"
        f"⏰ Інтервал: <code>{start_time_str} – {end_time_str}</code>\n"
        f"⏱️ Тривалість: <b>{pdf_report.fmt_duration(duration_min)}</b>\n"
        f"💬 <i>{html.escape(raw_text)}</i>"
    )
    await message.answer(card_text, parse_mode="HTML", reply_markup=get_main_keyboard())


@router.message()
async def handle_other_message(message: Message):
    if not message.from_user or message.from_user.id != get_owner_id():
        await message.answer("❌ Ви не можете виконати цю дію.", reply_markup=get_main_keyboard())


async def scheduled_daily_report(bot: Bot):
    now = datetime.now(LOCAL_TZ)
    work_date = now.strftime("%Y-%m-%d")
    logger.info(f"Running scheduled daily report for {work_date}")

    owner_id = get_owner_id()
    users = [user_id for user_id in db.get_users_with_active_or_tasks_today(work_date) if user_id == owner_id]
    for user_id in users:
        tasks = db.get_tasks_for_date(user_id, work_date)
        if tasks:
            month_work_min = get_month_work_minutes(user_id, now)
            total_work_min = sum(t["duration_min"] for t in tasks if not t["is_break"])
            total_break_min = sum(t["duration_min"] for t in tasks if t["is_break"])
            task_count = len([t for t in tasks if not t["is_break"]])

            summary_text = (
                f"📋 <b>Автоматичний підсумок дня ({work_date})</b>\n\n"
                f"⏱️ Відпрацьовано: <b>{pdf_report.fmt_duration(total_work_min)}</b>\n"
                f"📊 Задач виконано: <b>{task_count}</b>\n"
                f"☕ Перерви: <b>{pdf_report.fmt_duration(total_break_min)}</b>\n"
                f"📆 Відпрацьовано за місяць: <b>{pdf_report.fmt_duration(month_work_min)}</b>\n\n"
                "📄 Ваш PDF-звіт:"
            )
            try:
                await bot.send_message(user_id, summary_text, parse_mode="HTML")
                pdf_bytes = await asyncio.to_thread(pdf_report.build_daily_pdf, tasks, work_date)
                document = BufferedInputFile(pdf_bytes, filename=f"report_{work_date}.pdf")
                await bot.send_document(user_id, document, caption=f"📊 PDF-звіт за {work_date}")
            except Exception as e:
                logger.error(f"Failed to send scheduled report to user {user_id}: {e}")

        state = db.get_user_state(user_id)
        if state:
            db.set_user_state(user_id, state["last_event_time"], 0)


async def main():
    if not BOT_TOKEN:
        logger.error("BOT_TOKEN is not set in environment variables.")
        return

    get_owner_id()
    db.init_db()

    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()
    dp.include_router(router)

    scheduler = AsyncIOScheduler(timezone=TIMEZONE_STR)
    hour, minute = map(int, DAILY_REPORT_TIME.split(":"))
    scheduler.add_job(scheduled_daily_report, "cron", hour=hour, minute=minute, args=[bot])
    scheduler.start()

    logger.info("Bot started polling...")
    try:
        await dp.start_polling(bot)
    finally:
        scheduler.shutdown()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())