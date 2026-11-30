import os
import asyncio
import logging
import httpx
from pydantic import BaseModel, Field
from google import genai
from google.genai import types

logger = logging.getLogger(__name__)


class VoiceAnalysisResult(BaseModel):
    raw_text: str = Field(description="Дословная расшифровка голосового сообщения")
    title: str = Field(description="Короткое, чёткое название выполненной задачи (до 10 слов) на языке оригинала, без слов-паразитов")
    is_break: bool = Field(description="true, если пользователь говорит про обед, отдых или перерыв; иначе false")


async def _process_with_deepseek(audio_bytes: bytes, api_key: str) -> dict:
    headers = {"Authorization": f"Bearer {api_key}"}

    async with httpx.AsyncClient(timeout=30.0) as http_client:
        # Шаг 1: Speech-to-Text (Ogg Opus напрямую из Telegram)
        asr_resp = await http_client.post(
            "https://api.deepseek.com/v1/tools/asr",
            headers=headers,
            files={"file": ("voice.ogg", audio_bytes, "audio/ogg")},
        )
        asr_resp.raise_for_status()
        raw_text = asr_resp.json()["text"].strip()

        # Шаг 2: Выделяем короткое название задачи и признак перерыва
        system_prompt = (
            "Ты анализируешь расшифровку голосового сообщения, в котором пользователь отчитывается о работе. "
            "Верни строго JSON с полями:\n"
            '- "raw_text": исходный текст расшифровки;\n'
            '- "title": короткое, чёткое название задачи (до 10 слов) на языке оригинала, без слов-паразитов;\n'
            '- "is_break": true, если пользователь говорит про обед, отдых или перерыв, иначе false.'
        )

        chat_resp = await http_client.post(
            "https://api.deepseek.com/v1/chat/completions",
            headers={**headers, "Content-Type": "application/json"},
            json={
                "model": "deepseek-chat",
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": raw_text},
                ],
                "response_format": {"type": "json_object"},
                "temperature": 0.1,
            },
        )
        chat_resp.raise_for_status()
        content = chat_resp.json()["choices"][0]["message"]["content"]

    result = VoiceAnalysisResult.model_validate_json(content)
    return result.model_dump()


async def _process_with_gemini(audio_bytes: bytes, api_key: str) -> dict:
    client = genai.Client(api_key=api_key)

    prompt = (
        "Прослушай аудиозапись голосового сообщения пользователя, который отчитывается о проделанной работе. "
        "Верни JSON со следующими полями:\n"
        "1. raw_text: дословная расшифровка голоса.\n"
        "2. title: короткое название задачи (до 10 слов) на языке оригинала.\n"
        "3. is_break: true, если это перерыв/обед/отдых, иначе false."
    )

    audio_part = types.Part.from_bytes(data=audio_bytes, mime_type="audio/ogg")

    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=VoiceAnalysisResult,
        thinking_config=types.ThinkingConfig(thinking_budget=0),
        temperature=0.1,
    )

    models = ["gemini-3.8-flash", "gemini-3.5-flash"]

    for attempt, model_name in enumerate(models):
        try:
            response = await client.aio.models.generate_content(
                model=model_name,
                contents=[audio_part, prompt],
                config=config,
            )
            result_json = VoiceAnalysisResult.model_validate_json(response.text)
            return result_json.model_dump()
        except Exception as e:
            if ("503" in str(e) or "UNAVAILABLE" in str(e)) and attempt < len(models) - 1:
                await asyncio.sleep(2)
                continue
            raise


async def process_voice(audio_bytes: bytes) -> dict:
    deepseek_key = os.getenv("DEEPSEEK_API_KEY")
    gemini_key = os.getenv("GEMINI_API_KEY")

    # 1. Сначала пробуем DeepSeek
    if deepseek_key:
        try:
            return await _process_with_deepseek(audio_bytes, deepseek_key)
        except Exception as e:
            logger.warning("DeepSeek failed, falling back to Gemini: %s", e)
            if not gemini_key:
                raise

    # 2. Резерв — Gemini
    if not gemini_key:
        raise ValueError("Neither DEEPSEEK_API_KEY nor GEMINI_API_KEY is set.")

    return await _process_with_gemini(audio_bytes, gemini_key)