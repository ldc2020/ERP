"""调用 OpenAI 兼容的视觉模型（默认 DeepSeek）识别单据照片。"""

import base64
import json
import time
from dataclasses import dataclass
from typing import Optional

from app.core.config import settings
from app.core.outbound import OutboundError, post
from app.modules.intake.prompt import SYSTEM_PROMPT, USER_PROMPT
from app.modules.intake.schema import RecognitionError, extract_json, normalize


@dataclass
class Recognition:
    result: dict
    raw: str
    model: str
    latency_ms: int
    tokens: Optional[int]


def configured() -> bool:
    return bool(settings.AI_VISION_API_KEY and settings.AI_VISION_MODEL and settings.AI_VISION_BASE_URL)


def endpoint() -> str:
    base = settings.AI_VISION_BASE_URL.rstrip("/")
    return base if base.endswith("/chat/completions") else f"{base}/chat/completions"


async def recognize(images: list[bytes]) -> Recognition:
    """images 为 JPEG 字节。失败时抛出 RecognitionError，消息可直接展示给用户。"""

    if not configured():
        raise RecognitionError("尚未配置识别服务（AI_VISION_API_KEY、AI_VISION_MODEL）")
    content = [{"type": "text", "text": USER_PROMPT}] + [{
        "type": "image_url",
        "image_url": {"url": f"data:image/jpeg;base64,{base64.b64encode(image).decode()}"},
    } for image in images]
    body = json.dumps({
        "model": settings.AI_VISION_MODEL,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": content}],
    }).encode()
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {settings.AI_VISION_API_KEY}"}
    started = time.monotonic()
    try:
        status, data = await post(
            endpoint(), body, headers, timeout=settings.AI_VISION_TIMEOUT, max_bytes=4 * 1024 * 1024, guard=False,
        )
    except OutboundError as error:
        raise RecognitionError(f"识别服务{error}")
    latency = int((time.monotonic() - started) * 1000)
    try:
        payload = json.loads(data)
    except ValueError:
        payload = {}
    if status != 200:
        detail = (payload.get("error") or {}).get("message") if isinstance(payload.get("error"), dict) else None
        hint = {401: "API Key 无效", 402: "账户余额不足", 429: "请求过于频繁或额度用尽"}.get(status, "")
        raise RecognitionError(f"识别服务返回 {status}{'：' + hint if hint else ''}{'（' + detail[:200] + '）' if detail else ''}")
    try:
        message = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise RecognitionError("识别服务的响应缺少结果")
    if not isinstance(message, str):
        raise RecognitionError("识别服务的响应缺少结果")
    usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
    tokens = usage.get("total_tokens") if isinstance(usage.get("total_tokens"), int) else None
    try:
        result = normalize(extract_json(message))
    except RecognitionError as error:
        error.raw = message[:20000]
        raise
    return Recognition(result=result, raw=message[:20000], model=str(payload.get("model") or settings.AI_VISION_MODEL),
                       latency_ms=latency, tokens=tokens)
