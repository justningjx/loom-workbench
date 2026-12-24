"""模型客户端：OpenAI 兼容流式接口 + 可演示的本地模拟引擎。"""
from __future__ import annotations

import asyncio
import json
import re
from typing import AsyncIterator

import httpx

from . import config


class LLMError(Exception):
    pass


def live() -> bool:
    cfg = config.load()
    return bool(cfg.get("api_key")) and not cfg.get("demo_mode")


def _endpoint(base: str) -> str:
    base = (base or "").rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions"


async def stream(
    messages: list[dict],
    tools: list[dict] | None = None,
    model: str | None = None,
    temperature: float | None = None,
    meta: dict | None = None,
) -> AsyncIterator[dict]:
    cfg = config.load()
    if not live():
        async for ev in _mock_stream(messages, tools or [], meta or {}, cfg):
            yield ev
        return
    payload: dict = {
        "model": model or cfg["model"],
        "messages": messages,
        "temperature": cfg.get("temperature", 0.4) if temperature is None else temperature,
        "stream": True,
    }
    if tools:
        payload["tools"] = [{"type": "function", "function": t} for t in tools]
        payload["tool_choice"] = "auto"
    headers = {"Authorization": f"Bearer {cfg['api_key']}", "Content-Type": "application/json"}
    content = ""
    calls: dict[int, dict] = {}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=15)) as client:
            async with client.stream("POST", _endpoint(cfg["base_url"]), json=payload, headers=headers) as resp:
                if resp.status_code >= 400:
                    body = (await resp.aread()).decode("utf-8", "ignore")[:400]
                    raise LLMError(f"模型接口 {resp.status_code}：{body}")
                async for line in resp.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        obj = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    if obj.get("error"):
                        raise LLMError(str(obj["error"])[:300])
                    for ch in obj.get("choices", []):
                        delta = ch.get("delta") or {}
                        if delta.get("content"):
                            content += delta["content"]
                            yield {"type": "token", "text": delta["content"]}
                        for tc in delta.get("tool_calls") or []:
                            idx = tc.get("index", 0)
                            slot = calls.setdefault(idx, {"id": "", "name": "", "arguments": ""})
                            if tc.get("id"):
                                slot["id"] = tc["id"]
                            fn = tc.get("function") or {}
                            if fn.get("name"):
                                slot["name"] = fn["name"]
                            if fn.get("arguments"):
                                slot["arguments"] += fn["arguments"]
    except httpx.HTTPError as exc:
        raise LLMError(f"网络错误：{exc}") from exc
    clean = [{"id": v["id"] or f"call_{i}", "name": v["name"], "arguments": v["arguments"] or "{}"} for i, v in sorted(calls.items()) if v["name"]]
    yield {"type": "final", "content": content, "tool_calls": clean}


async def complete(messages: list[dict], model: str | None = None, max_tokens: int = 256) -> str:
    """非流式一次性补全（用于会话标题、团队总结等）。"""
    cfg = config.load()
    if not live():
        return ""
    payload = {"model": model or cfg["model"], "messages": messages, "temperature": 0.2, "max_tokens": max_tokens}
    headers = {"Authorization": f"Bearer {cfg['api_key']}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post(_endpoint(cfg["base_url"]), json=payload, headers=headers)
        if r.status_code >= 400:
            raise LLMError(f"模型接口 {r.status_code}：{r.text[:300]}")
        data = r.json()
        return (data["choices"][0]["message"].get("content") or "").strip()


async def test_connection() -> dict:
    cfg = config.load()
    if not cfg.get("api_key"):
        return {"ok": False, "message": "还没有填写 API Key"}
    try:
        txt = await complete([{"role": "user", "content": "回复两个字：可用"}], max_tokens=16)
        return {"ok": True, "message": f"连接成功，模型返回：{txt[:40] or '(空)'}"}
    except LLMError as exc:
        return {"ok": False, "message": str(exc)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "message": f"连接失败：{exc}"}


# ---------------------------------------------------------------- 演示引擎
def _last_user(messages: list[dict]) -> str:
    for m in reversed(messages):
        if m.get("role") == "user":
            return str(m.get("content") or "")
    return ""


def _tool_context(messages: list[dict]) -> str:
    parts = [str(m.get("content") or "") for m in messages if m.get("role") == "tool"]
    return "\n".join(parts)


def _already_called(messages: list[dict], name: str) -> bool:
    return any(m.get("role") == "tool" and str(m.get("name") or "") == name for m in messages)


def _clean_line(s: str) -> str:
    s = re.sub(r"[#>*`_\-]{1,}", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _mock_final(messages: list[dict], meta: dict) -> str:
    question = _last_user(messages)
    role = meta.get("name") or meta.get("role") or "阿衡"
    ctx = _tool_context(messages)
    task = meta.get("task")
    head = f"**{role}**的处理结果" if not task else f"**{role}** · 任务「{task}」交付"
    bullets = []
    if ctx.strip():
        for m in re.finditer(r"\[(\d+)\]\s*《([^》]+)》第(\d+)段：\n?(.*?)(?=\n\n\[\d+\]|\Z)", ctx, re.S):
            n, doc, seg, text = m.group(1), m.group(2), m.group(3), _clean_line(m.group(4))
            if not text:
                continue
            sentence = text[:88] + ("…" if len(text) > 88 else "")
            bullets.append(f"- 「{sentence}」 ——《{doc}》第{seg}段 [{n}]")
            if len(bullets) >= 3:
                break
    if not bullets:
        bullets = [
            "- 先把目标写成一句可验收的话，再决定要不要拆给团队。",
            "- 需要外部事实时先联网核实，需要内部口径时先查知识库。",
            "- 结论、依据、下一步三段式，任何交付都适用。",
        ]
    if any(k in question for k in ("代码", "实现", "开发", "报错", "接口")):
        body = (
            "### 方案骨架\n"
            "1. 定边界：输入、输出、失败场景各写一句。\n"
            "2. 最小可运行版本跑通主链路，再加并发与缓存。\n"
            "3. 用真实数据回归，指标写进 README。\n\n"
            "### 关键代码\n"
            "```python\n"
            "def handle(payload: dict) -> dict:\n"
            "    \"\"\"最小实现：先校验，再执行，最后统一返回结构。\"\"\"\n"
            "    if not payload.get(\"text\"):\n"
            "        return {\"ok\": False, \"error\": \"text is required\"}\n"
            "    return {\"ok\": True, \"echo\": payload[\"text\"].strip()}\n"
            "```\n\n"
            "### 验证方式\n"
            "`python -c \"from app import handle; print(handle({'text':'hi'}))\"`"
        )
    elif any(k in question for k in ("对比", "选型", "竞品", "调研")):
        body = (
            "### 结论先行\n"
            "优先选能在团队内跑通闭环的方案，而不是参数最漂亮的方案。\n\n"
            "### 对比维度\n"
            "| 维度 | 方案 A | 方案 B |\n"
            "| --- | --- | --- |\n"
            "| 上手成本 | 低 | 中 |\n"
            "| 可观测性 | 中 | 高 |\n"
            "| 扩展性 | 高 | 高 |\n\n"
            "### 建议\n"
            "先用 A 跑两周真实流量，再把瓶颈模块换成 B。"
        )
    else:
        body = (
            "### 结论\n"
            f"关于「{question[:40] or '这个问题'}」，按下面的路径推进即可。\n\n"
            "### 依据\n" + "\n".join(bullets) + "\n\n"
            "### 下一步\n"
            "1. 把目标改写成一句可验收的话（谁、在什么场景、达成什么）。\n"
            "2. 事实类内容交给阿探联网核实，内部口径交给阿书查知识库。\n"
            "3. 固定流程的活直接交给对应团队跑一遍，结论沉淀成笔记。"
        )
    tail = "" if task else "\n\n> 演示模式输出：在「设置」里填入密钥并关闭演示模式，即切换为真实模型推理。"
    return f"{head}\n\n{body}{tail}"


async def _mock_stream(messages: list[dict], tools: list[dict] | None, meta: dict, cfg: dict) -> AsyncIterator[dict]:
    tools = tools or []
    question = _last_user(messages)
    names = [t["name"] for t in tools]

    # 第一次：如果问题需要查资料，先演示一次真实的知识库检索
    if "search_docs" in names and not _already_called(messages, "search_docs") and not _already_called(messages, "web_search"):
        if any(k in question for k in ("知识库", "手册", "规范", "流程", "交付", "标准", "文档", "笔记")) or len(question) > 8:
            args = json.dumps({"query": question[:60]}, ensure_ascii=False)
            await asyncio.sleep(0.15)
            yield {"type": "final", "content": "", "tool_calls": [{"id": "call_mock_doc", "name": "search_docs", "arguments": args}]}
            return

    text = _mock_final(messages, meta)
    step = 3
    delay = max(cfg.get("stream_delay", 12), 1) / 1000
    for i in range(0, len(text), step):
        yield {"type": "token", "text": text[i:i + step]}
        await asyncio.sleep(delay * 0.5)
    yield {"type": "final", "content": text, "tool_calls": []}