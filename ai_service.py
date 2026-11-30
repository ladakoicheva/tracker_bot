import os
import asyncio
from pydantic import BaseModel, Field
from google import genai
from google.genai import types


class VoiceAnalysisResult(BaseModel):
    raw_text: str = Field(description="Дословная расшифровка голосового сообщения")
    title: str = Field(description="Короткое, чёткое название выполненной задачи (до 10 слов) на языке оригинала, без слов-паразитов")
    is_break: bool = Field(description="true, если пользователь говорит про обед, отдых или перерыв; иначе false")


async def process_voice(audio_bytes: bytes) -> dict:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY is not set in environment variables.")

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

    models = ["gemini-3.8-flash", "gemini-3.8-flash", "gemini-3.5-flash"]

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