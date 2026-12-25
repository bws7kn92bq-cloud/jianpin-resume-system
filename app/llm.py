"""大模型调用层：OpenAI 兼容接口（Kimi / DeepSeek / 通义），带重试、JSON 解析、主备切换、成本记录。"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, field

import httpx
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))


class LLMError(Exception):
    pass


@dataclass
class Provider:
    name: str
    api_key: str
    base_url: str
    model: str

    @property
    def ok(self) -> bool:
        return bool(self.api_key and self.base_url and self.model)


@dataclass
class Usage:
    calls: int = 0
    failures: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    seconds: float = 0.0
    cache_hits: int = 0
    log: list = field(default_factory=list)


def providers() -> list[Provider]:
    ps = [
        Provider("kimi", os.getenv("KIMI_API_KEY", ""), os.getenv("KIMI_BASE_URL", "https://api.moonshot.cn/v1"),
                 os.getenv("KIMI_MODEL") or "kimi-k3"),
        Provider("backup", os.getenv("BACKUP_API_KEY", ""), os.getenv("BACKUP_BASE_URL", ""), os.getenv("BACKUP_MODEL", "")),
    ]
    # LLM_ORDER=backup,kimi 表示百炼（通义）为主、Kimi 为备
    order = [x.strip() for x in os.getenv("LLM_ORDER", "kimi,backup").split(",") if x.strip()]
    ps.sort(key=lambda p: order.index(p.name) if p.name in order else 99)
    return [p for p in ps if p.ok]


def model_label() -> str:
    ps = providers()
    return ps[0].model if ps else "none"


CACHE_DIR = os.getenv("LLM_CACHE_DIR") or os.path.join(os.path.dirname(__file__), "..", "data", "llm_cache")
USAGE = Usage()
_SEM = asyncio.Semaphore(int(os.getenv("LLM_CONCURRENCY", "8")))
_FATAL = ("insufficient balance", "suspended", "invalid_authentication", "Incorrect API key", "Arrearage", "InvalidApiKey")


def _proxy() -> str | None:
    """本机只能经代理解析外网域名，所以要走代理；但不能让 httpx 自己读环境（trust_env），
    因为 NO_PROXY 里的 [::1] 会被它当成非法端口直接报错。LLM_PROXY=none 可强制直连。"""
    v = os.getenv("LLM_PROXY") or os.getenv("HTTPS_PROXY") or os.getenv("https_proxy") or os.getenv("ALL_PROXY") or ""
    return None if v in ("", "none") else v


def _thinking_args() -> dict:
    """百炼思考开关：LLM_THINKING=0 关闭；=1 开启，可用 LLM_THINKING_BUDGET 限制思考 token 数（提速又保稳定）。"""
    if os.getenv("LLM_THINKING", "1") == "0":
        return {"enable_thinking": False}
    b = os.getenv("LLM_THINKING_BUDGET", "")
    return {"enable_thinking": True, **({"thinking_budget": int(b)} if b else {})}


def extract_json(text: str):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            return json.loads(m.group(0))
        raise


async def chat_json(system: str, user: str, *, temperature: float = 0.0, max_tokens: int = 6000,
                    retries: int = 3, tag: str = "") -> dict:
    """返回解析好的 JSON。主模型失败会重试，再切换备用模型。"""
    ps = providers()
    if os.getenv("LLM_MOCK") == "1":
        from . import mock_llm
        return mock_llm.respond(system, user)
    cache_on = os.getenv("LLM_CACHE", "1") != "0"
    key = hashlib.sha256(f"{system}\x00{user}".encode()).hexdigest()[:32]
    cpath = os.path.join(CACHE_DIR, key + ".json")
    if cache_on and os.path.exists(cpath):  # 演示兜底：同样的输入直接复用上次结果，不再调用模型、不受网络影响
        USAGE.cache_hits += 1
        with open(cpath, encoding="utf-8") as f:
            return json.load(f)
    if not ps:
        raise LLMError("没有配置可用的大模型 API Key（.env）")
    out = await _call(ps, system, user, temperature=temperature, max_tokens=max_tokens, retries=retries, tag=tag)
    if cache_on:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(cpath, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False)
    return out


def clear_cache():
    if os.path.isdir(CACHE_DIR):
        for fn in os.listdir(CACHE_DIR):
            os.remove(os.path.join(CACHE_DIR, fn))


async def _call(ps, system, user, *, temperature, max_tokens, retries, tag) -> dict:
    last = None
    for p in ps:
        for attempt in range(retries):
            async with _SEM:
                t0 = time.time()
                cap = int(os.getenv("LLM_MAX_CALLS") or 0)  # 公网试用的花费上限，失败重试也算；0 = 不限
                if cap and USAGE.calls + USAGE.failures >= cap:
                    raise LLMError("试用次数已用完，请联系提供试用的人")
                try:
                    async with httpx.AsyncClient(timeout=180, trust_env=False, proxy=_proxy()) as c:
                        r = await c.post(f"{p.base_url}/chat/completions",
                                         headers={"Authorization": f"Bearer {p.api_key}"},
                                         json={"model": p.model, "temperature": temperature, "max_tokens": max_tokens,
                                               "response_format": {"type": "json_object"},
                                               **(_thinking_args() if p.name == "backup" else {}),
                                               "messages": [{"role": "system", "content": system},
                                                            {"role": "user", "content": user}]})
                    dt = time.time() - t0
                    if r.status_code != 200:
                        msg = r.text[:300]
                        if any(f in msg for f in _FATAL):
                            last = LLMError(f"{p.name} 账号不可用：{msg}")
                            break  # 换下一家
                        raise LLMError(f"{p.name} HTTP {r.status_code}: {msg}")
                    d = r.json()
                    u = d.get("usage", {})
                    USAGE.calls += 1
                    USAGE.prompt_tokens += u.get("prompt_tokens", 0)
                    USAGE.completion_tokens += u.get("completion_tokens", 0)
                    USAGE.seconds += dt
                    USAGE.log.append({"tag": tag, "provider": p.name, "model": p.model, "sec": round(dt, 1),
                                      "pt": u.get("prompt_tokens", 0), "ct": u.get("completion_tokens", 0)})
                    content = d["choices"][0]["message"].get("content") or ""
                    return extract_json(content)
                except (httpx.HTTPError, LLMError, json.JSONDecodeError, KeyError) as e:
                    USAGE.failures += 1
                    last = e
                    await asyncio.sleep(1.5 * (attempt + 1))
    raise LLMError(str(last))
