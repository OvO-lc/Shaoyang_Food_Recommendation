"""可选的开源大模型客户端（Ollama / 任意 OpenAI 兼容接口）。

未配置 FOODREC_LLM_BASE_URL 时，`available()` 返回 False，调用方自动回退到
基于数据集字段的模板生成，保证系统在完全离线、无模型的环境下也能运行。

配置示例（本地 Ollama + Qwen2.5）：
    set FOODREC_LLM_BASE_URL=http://127.0.0.1:11434/v1
    set FOODREC_LLM_MODEL=qwen2.5:7b
"""
from __future__ import annotations

import json
import urllib.request
from typing import Optional

from . import config


def available() -> bool:
    return bool(config.LLM_BASE_URL)


def chat(system: str, user: str, temperature: float = 0.3) -> Optional[str]:
    """调用 OpenAI 兼容的 /chat/completions。失败返回 None（调用方回退）。"""
    if not available():
        return None
    url = config.LLM_BASE_URL.rstrip("/") + "/chat/completions"
    payload = {
        "model": config.LLM_MODEL,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {config.LLM_API_KEY}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=config.LLM_TIMEOUT) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        return body["choices"][0]["message"]["content"].strip()
    except Exception:  # noqa: BLE001
        return None
