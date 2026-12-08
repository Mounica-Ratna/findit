"""Shared Google ADK runner helper using GEMINI_API_KEY."""

from __future__ import annotations

import asyncio
import json
import os
import re
from typing import Any

from app.config import get_settings


def _extract_json(text: str) -> Any:
    """Extract a JSON object or array from model output."""
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned)
    if fence:
        cleaned = fence.group(1).strip()
    return json.loads(cleaned)


async def run_adk_prompt(
    agent_name: str,
    instruction: str,
    prompt: str,
    image_bytes: bytes | None = None,
    image_mime: str | None = None,
    images: list[tuple[bytes, str]] | None = None,
) -> str:
    """Execute a single-turn Google ADK LlmAgent call with Gemini 2.5 Flash."""
    settings = get_settings()
    if settings.gemini_api_key:
        os.environ.setdefault("GOOGLE_API_KEY", settings.gemini_api_key)

    from google.adk.agents import LlmAgent
    from google.adk.runners import Runner
    from google.adk.sessions import InMemorySessionService
    from google.genai import types

    agent = LlmAgent(
        name=agent_name,
        model="gemini-2.5-flash",
        instruction=instruction,
    )
    session_service = InMemorySessionService()
    session = await session_service.create_session(app_name="findit", user_id="system")
    runner = Runner(agent=agent, app_name="findit", session_service=session_service)

    parts: list[types.Part] = [types.Part.from_text(text=prompt)]
    all_images = list(images or [])
    if image_bytes and image_mime:
        all_images.insert(0, (image_bytes, image_mime))
    for data, mime in all_images:
        parts.append(types.Part.from_bytes(data=data, mime_type=mime))

    content = types.Content(role="user", parts=parts)
    final_text = ""
    async for event in runner.run_async(user_id="system", session_id=session.id, new_message=content):
        if event.is_final_response() and event.content and event.content.parts:
            final_text = "".join(p.text or "" for p in event.content.parts)
    return final_text


def run_adk_json(
    agent_name: str,
    instruction: str,
    prompt: str,
    image_bytes: bytes | None = None,
    image_mime: str | None = None,
    images: list[tuple[bytes, str]] | None = None,
) -> Any:
    """Run an ADK prompt from sync code (or from inside a running loop) and parse JSON."""
    coro = run_adk_prompt(agent_name, instruction, prompt, image_bytes, image_mime, images)
    try:
        asyncio.get_running_loop()
        in_loop = True
    except RuntimeError:
        in_loop = False

    if in_loop:
        # asyncio.run() cannot nest inside an active loop, so run it on a worker thread.
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            text = pool.submit(asyncio.run, coro).result()
    else:
        text = asyncio.run(coro)
    return _extract_json(text)
