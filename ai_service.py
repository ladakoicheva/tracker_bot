import os
import asyncio
from pydantic import BaseModel, Field
from google import genai
from google.genai import types


class VoiceAnalysisResult(BaseModel):
    raw_text: str = Field(description="Дослівна розшифровка голосового повідомлення")
    title: str = Field(description="Коротка, чітка назва виконаної задачі (до 10 слів) мовою оригіналу, без слів-паразитів")
    is_break: bool = Field(description="true, якщо користувач говорить про обід, відпочинок або перерву; інакше false")


async def process_voice(audio_bytes: bytes) -> dict:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY is not set in environment variables.")

    client = genai.Client(api_key=api_key)

    prompt = (
        "Прослухай аудіозапис голосового повідомлення користувача, який звітує про виконану роботу. "
        "Поверни JSON з такими полями:\n"
        "1. raw_text: дослівна розшифровка голосу.\n"
        "2. title: коротка назва задачі (до 10 слів) мовою оригіналу.\n"
        "3. is_break: true, якщо це перерва/обід/відпочинок, інакше false."
    )

    audio_part = types.Part.from_bytes(data=audio_bytes, mime_type="audio/ogg")

    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=VoiceAnalysisResult,
        thinking_config=types.ThinkingConfig(thinking_budget=0),
        temperature=0.1,
    )

    for attempt in range(3):
        try:
            response = await client.aio.models.generate_content(
                model="gemini-3.8-flash",
                contents=[audio_part, prompt],
                config=config,
            )
            result_json = VoiceAnalysisResult.model_validate_json(response.text)
            return result_json.model_dump()
        except Exception as e:
            if ("503" in str(e) or "UNAVAILABLE" in str(e)) and attempt < 2:
                await asyncio.sleep(2 * (attempt + 1))
                continue
            raise