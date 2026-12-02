import io
import os
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import ai_service
import bot


OWNER_ID = 1026991993
OTHER_ID = 123456789


def message(user_id, **kwargs):
    return SimpleNamespace(
        from_user=SimpleNamespace(id=user_id),
        answer=AsyncMock(),
        answer_photo=AsyncMock(),
        answer_document=AsyncMock(),
        **kwargs,
    )


class AccessTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"OWNER_TELEGRAM_ID": str(OWNER_ID)})
        self.env.start()
        self.addCleanup(self.env.stop)

    async def test_other_user_cannot_modify_state_or_send_voice(self):
        with patch.object(bot.db, "set_user_state") as state, \
                patch.object(bot.db, "add_task") as add_task, \
                patch.object(bot.ai_service, "process_voice", new_callable=AsyncMock) as process:
            for handler in (bot.handle_start_work, bot.handle_pause_work, bot.handle_voice_message):
                msg = message(OTHER_ID)
                await handler(msg)
                self.assertIn("не можете", msg.answer.await_args.args[0])
            state.assert_not_called()
            add_task.assert_not_called()
            process.assert_not_awaited()

    async def test_owner_can_start_pause_and_record_voice(self):
        now = datetime.now(timezone.utc)
        msg = message(OWNER_ID, date=now, voice=SimpleNamespace(file_id="voice"))
        msg.bot = SimpleNamespace(
            get_file=AsyncMock(return_value=SimpleNamespace(file_path="voice.ogg")),
            download_file=AsyncMock(return_value=io.BytesIO(b"audio")),
        )
        with patch.object(bot.db, "set_user_state") as state, \
                patch.object(bot.db, "get_user_state", return_value={
                    "is_active": 1, "last_event_time": now.isoformat(),
                }), \
                patch.object(bot.db, "add_task") as add_task, \
                patch.object(bot.ai_service, "process_voice", new_callable=AsyncMock,
                             return_value={"title": "Task", "raw_text": "Task", "is_break": False}):
            await bot.handle_start_work(msg)
            await bot.handle_pause_work(msg)
            await bot.handle_voice_message(msg)
            self.assertEqual(state.call_count, 3)
            self.assertTrue(all(call.args[0] == OWNER_ID for call in state.call_args_list))
            self.assertEqual(add_task.call_args.kwargs["user_id"], OWNER_ID)

    async def test_language_error_does_not_save_task_or_advance_timer(self):
        now = datetime.now(timezone.utc)
        msg = message(OWNER_ID, date=now, voice=SimpleNamespace(file_id="voice"))
        msg.bot = SimpleNamespace(
            get_file=AsyncMock(return_value=SimpleNamespace(file_path="voice.ogg")),
            download_file=AsyncMock(return_value=io.BytesIO(b"audio")),
        )
        with patch.object(bot.db, "get_user_state", return_value={
                "is_active": 1, "last_event_time": now.isoformat(),
             }), patch.object(bot.db, "set_user_state") as state, \
                patch.object(bot.db, "add_task") as add_task, \
                patch.object(bot.ai_service, "process_voice", new_callable=AsyncMock,
                             side_effect=ai_service.VoiceLanguageError("Невідома мова")):
            await bot.handle_voice_message(msg)
            self.assertIn("Невідома мова", msg.answer.await_args.args[0])
            add_task.assert_not_called()
            state.assert_not_called()

    async def test_visitor_reports_and_analytics_use_owner_id(self):
        chart = lambda *args: io.BytesIO(b"chart")
        with patch.object(bot.db, "get_tasks_for_date", return_value=[]) as daily, \
                patch.object(bot.db, "get_tasks_for_period", return_value=[]) as period, \
                patch.object(bot.db, "get_available_months", return_value=["2026-01"]) as months, \
                patch.object(bot.charts, "build_period_chart", side_effect=chart):
            await bot.handle_daily_summary(message(OTHER_ID))
            await bot.handle_analytics_menu(message(OTHER_ID))
            await bot.cmd_analytics_n(message(OTHER_ID, text="/analytics 7"))
            callback = SimpleNamespace(
                from_user=SimpleNamespace(id=OTHER_ID), data="analytics_7",
                message=SimpleNamespace(edit_media=AsyncMock(), edit_caption=AsyncMock()),
                answer=AsyncMock(),
            )
            await bot.handle_analytics_callback(callback)
            callback.data = "analytics_archive"
            await bot.handle_analytics_callback(callback)
            callback.data = "archive_month_2026-01"
            await bot.handle_archive_month_callback(callback)
            self.assertEqual(daily.call_args.args[0], OWNER_ID)
            self.assertEqual(months.call_args.args[0], OWNER_ID)
            self.assertEqual(period.call_count, 5)
            self.assertTrue(all(call.args[0] == OWNER_ID for call in period.call_args_list))

    async def test_other_messages_are_rejected(self):
        msg = message(OTHER_ID)
        await bot.handle_other_message(msg)
        self.assertIn("не можете", msg.answer.await_args.args[0])

    async def test_owner_welcome_and_analytics_period_are_in_ukrainian(self):
        welcome = message(OWNER_ID)
        await bot.cmd_start(welcome)
        self.assertIn("за допомогою ШІ", welcome.answer.await_args.args[0])

        with patch.object(bot.db, "get_tasks_for_period", return_value=[]), \
                patch.object(bot.charts, "build_period_chart", side_effect=lambda *args: io.BytesIO(b"chart")):
            for days in (1, 2, 7):
                msg = message(OTHER_ID, text=f"/analytics {days}")
                await bot.cmd_analytics_n(msg)
                self.assertIn(f"{days} дн.", msg.answer_photo.await_args.kwargs["caption"])

    async def test_visitor_receives_owner_tasks_in_daily_pdf(self):
        tasks = [{"duration_min": 30, "is_break": 0, "title": "Owner task"}]
        msg = message(OTHER_ID)
        with patch.object(bot.db, "get_tasks_for_date", return_value=tasks) as daily, \
                patch.object(bot.db, "get_tasks_for_period", return_value=tasks), \
                patch.object(bot.pdf_report, "build_daily_pdf", return_value=b"pdf") as build_pdf:
            await bot.handle_daily_summary(msg)
            self.assertEqual(daily.call_args.args[0], OWNER_ID)
            self.assertEqual(build_pdf.call_args.args[0], tasks)
            msg.answer_document.assert_awaited_once()

    async def test_daily_summaries_include_month_total_without_breaks(self):
        now = datetime(2026, 12, 1, 22, 0, tzinfo=bot.LOCAL_TZ)
        tasks = [{"duration_min": 30, "is_break": 0}]
        monthly_tasks = tasks + [
            {"duration_min": 75, "is_break": 0},
            {"duration_min": 40, "is_break": 1},
        ]
        msg = message(OTHER_ID)
        telegram = SimpleNamespace(send_message=AsyncMock(), send_document=AsyncMock())
        with patch.object(bot, "datetime") as clock, \
                patch.object(bot.db, "get_tasks_for_date", return_value=tasks), \
                patch.object(bot.db, "get_tasks_for_period", return_value=monthly_tasks) as period, \
                patch.object(bot.db, "get_users_with_active_or_tasks_today", return_value=[OWNER_ID]), \
                patch.object(bot.db, "get_user_state", return_value=None), \
                patch.object(bot.pdf_report, "build_daily_pdf", return_value=b"pdf"):
            clock.now.return_value = now
            await bot.handle_daily_summary(msg)
            await bot.scheduled_daily_report(telegram)
            self.assertIn("Відпрацьовано за місяць: <b>1 год 45 хв</b>", msg.answer.await_args.args[0])
            self.assertIn("Відпрацьовано за місяць: <b>1 год 45 хв</b>", telegram.send_message.await_args.args[1])
            self.assertEqual(period.call_count, 2)
            period.assert_called_with(OWNER_ID, "2026-12-01", "2026-12-01")
            telegram.send_document.assert_awaited_once()

    async def test_empty_day_still_shows_month_total(self):
        now = datetime(2026, 12, 15, 12, 0, tzinfo=bot.LOCAL_TZ)
        msg = message(OTHER_ID)
        with patch.object(bot, "datetime") as clock, \
                patch.object(bot.db, "get_tasks_for_date", return_value=[]), \
                patch.object(bot.db, "get_tasks_for_period", return_value=[
                    {"duration_min": 120, "is_break": 0},
                ]) as period:
            clock.now.return_value = now
            await bot.handle_daily_summary(msg)
            period.assert_called_once_with(OWNER_ID, "2026-12-01", "2026-12-15")
            self.assertIn("Відпрацьовано за місяць: 2 год", msg.answer.await_args.args[0])
            msg.answer_document.assert_not_awaited()

    async def test_scheduler_ignores_other_users(self):
        telegram = SimpleNamespace(send_message=AsyncMock(), send_document=AsyncMock())
        with patch.object(bot.db, "get_users_with_active_or_tasks_today",
                          return_value=[OTHER_ID, OWNER_ID]), \
                patch.object(bot.db, "get_tasks_for_date", return_value=[]) as daily, \
                patch.object(bot.db, "get_user_state", return_value={
                    "last_event_time": "2026-01-01T10:00:00+00:00",
                }) as get_state, \
                patch.object(bot.db, "set_user_state") as set_state:
            await bot.scheduled_daily_report(telegram)
            self.assertEqual(daily.call_args.args[0], OWNER_ID)
            get_state.assert_called_once_with(OWNER_ID)
            set_state.assert_called_once_with(OWNER_ID, "2026-01-01T10:00:00+00:00", 0)
            telegram.send_message.assert_not_awaited()

    def test_owner_id_is_required_and_valid(self):
        for value in ("", "0", "-1", "abc"):
            with self.subTest(value=value), patch.dict(os.environ, {"OWNER_TELEGRAM_ID": value}):
                with self.assertRaises(ValueError):
                    bot.get_owner_id()


class VoiceLanguageTests(unittest.IsolatedAsyncioTestCase):
    async def test_routing_uses_local_ukrainian_and_deepseek_russian(self):
        result = {"raw_text": "text", "title": "title", "is_break": False}
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "key"}, clear=True), \
                patch.object(ai_service.asyncio, "to_thread", new_callable=AsyncMock) as detect, \
                patch.object(ai_service, "_process_with_deepseek", new_callable=AsyncMock,
                             return_value=result) as process:
            for language, text in (("ru", None), ("uk", "Виконала завдання")):
                detect.return_value = (language, text)
                self.assertEqual(await ai_service.process_voice(b"audio"), result)
                process.assert_awaited_with(b"audio", "key", text)

    async def test_detection_rejects_uncertain_or_unsupported_language(self):
        model = MagicMock()
        with patch.object(ai_service, "_whisper_model", model):
            for language, probability in (("uk", 0.4), ("zh", 0.99)):
                model.transcribe.return_value = (iter([]), SimpleNamespace(
                    language=language, language_probability=probability))
                with self.assertRaises(ai_service.VoiceLanguageError):
                    ai_service._detect_and_transcribe(b"audio")

    async def test_deepseek_cannot_replace_original_transcription(self):
        response = MagicMock()
        response.json.return_value = {"choices": [{"message": {
            "content": '{"raw_text":"译文","title":"Задача","is_break":false}'
        }}]}
        client = MagicMock()
        client.post = AsyncMock(return_value=response)
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=None)
        with patch.object(ai_service.httpx, "AsyncClient", return_value=client):
            result = await ai_service._process_with_deepseek(b"audio", "key", "Виконала завдання")
        self.assertEqual(result["raw_text"], "Виконала завдання")
        self.assertEqual(client.post.await_count, 1)
        self.assertEqual(client.post.await_args.kwargs["json"]["model"], "deepseek-flash")

    async def test_chinese_asr_result_is_not_saved_or_sent_to_chat(self):
        response = MagicMock()
        response.json.return_value = {"text": "中文"}
        client = MagicMock()
        client.post = AsyncMock(return_value=response)
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=None)
        with patch.object(ai_service.httpx, "AsyncClient", return_value=client):
            with self.assertRaises(ai_service.VoiceLanguageError):
                await ai_service._process_with_deepseek(b"audio", "key")
        self.assertEqual(client.post.await_count, 1)


if __name__ == "__main__":
    unittest.main()
