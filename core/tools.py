"""工具注册中心：OpenAI function-calling 协议 + 风险分级 + 可插拔开关。"""
from __future__ import annotations

import ast
import ipaddress
import json
import math
import re
import socket
from urllib.parse import urlparse

import httpx

from . import config, rag, store

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"

REGISTRY: dict[str, dict] = {
    "search_docs": {
        "label": "知识库检索",
        "icon": "📚",
        "category": "知识",
        "desc": "在团队知识库中做 BM25 检索，返回相关段落与出处。",
        "risk": "low",
        "enabled": True,
        "schema": {
            "name": "search_docs",
            "description": "检索团队知识库，返回最相关的段落及其文档名。回答知识库相关问题时先调用它。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "检索关键词或问题"},
                    "workspace_id": {"type": "string", "description": "限定知识空间 id，可留空表示全部"},
                },
                "required": ["query"],
            },
        },
    },
    "web_search": {
        "label": "联网搜索",
        "icon": "🌐",
        "category": "网络",
        "desc": "抓取公开搜索结果（标题 / 链接 / 摘要），用于补充知识库之外的信息。",
        "risk": "low",
        "enabled": True,
        "schema": {
            "name": "web_search",
            "description": "搜索公开网络，返回标题、链接和摘要。适合查最新信息。",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "搜索词"}},
                "required": ["query"],
            },
        },
    },
    "open_page": {
        "label": "网页阅读",
        "icon": "📄",
        "category": "网络",
        "desc": "打开一个网页并抽取正文，用于核实细节。",
        "risk": "low",
        "enabled": True,
        "schema": {
            "name": "open_page",
            "description": "读取网页正文（已去除标签），返回标题与正文前 4000 字。",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string", "description": "完整 http(s) 链接"}},
                "required": ["url"],
            },
        },
    },
    "calculator": {
        "label": "计算器",
        "icon": "🧮",
        "category": "通用",
        "desc": "精确计算表达式，避免大模型口算错误。",
        "risk": "low",
        "enabled": True,
        "schema": {
            "name": "calculator",
            "description": "计算数学表达式，支持 + - * / ** % sqrt log sin 等。",
            "parameters": {
                "type": "object",
                "properties": {"expression": {"type": "string", "description": "如 (1280*0.85)+49"}},
                "required": ["expression"],
            },
        },
    },
    "save_note": {
        "label": "写入笔记",
        "icon": "🗒️",
        "category": "知识",
        "desc": "把结论沉淀到知识库，下次对话可被检索到（会进入审批或直接写入）。",
        "risk": "medium",
        "enabled": True,
        "schema": {
            "name": "save_note",
            "description": "把一条结论/笔记保存进知识库的笔记空间，便于后续检索。",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["title", "content"],
            },
        },
    },
    "run_python": {
        "label": "代码执行",
        "icon": "⚡",
        "category": "开发",
        "desc": "在本机子进程运行一段 Python（5 秒超时）。默认关闭，开启后每次执行都会请求审批。",
        "risk": "high",
        "enabled": False,
        "schema": {
            "name": "run_python",
            "description": "执行 Python 代码片段并返回 stdout。适合做数据处理与验证。",
            "parameters": {
                "type": "object",
                "properties": {"code": {"type": "string", "description": "完整可运行的 Python 代码"}},
                "required": ["code"],
            },
        },
    },
    "http_request": {
        "label": "HTTP 请求",
        "icon": "🔌",
        "category": "集成",
        "desc": "调用外部 REST API（Composio 式工具接入的最小实现）。默认关闭。",
        "risk": "high",
        "enabled": False,
        "schema": {
            "name": "http_request",
            "description": "发起 HTTP 请求调用外部 API，返回状态码与响应体前 2000 字。",
            "parameters": {
                "type": "object",
                "properties": {
                    "method": {"type": "string", "enum": ["GET", "POST", "PUT", "DELETE"]},
                    "url": {"type": "string"},
                    "body": {"type": "string", "description": "JSON 字符串，可留空"},
                },
                "required": ["url"],
            },
        },
    },
}


def settings() -> dict[str, dict]:
    """合并内置定义与用户开关（DB 覆盖）。"""
    rows = {r["name"]: r for r in store.q("SELECT * FROM tool_settings")}
    out = {}
    for name, meta in REGISTRY.items():
        m = json.loads(json.dumps(meta))
        row = rows.get(name)
        if row:
            m["enabled"] = bool(row["enabled"])
            m["requires_approval"] = bool(row["requires_approval"])
        else:
            m["requires_approval"] = m["risk"] == "high"
        out[name] = m
    return out


def update(name: str, enabled: bool | None = None, requires_approval: bool | None = None) -> None:
    cur = settings().get(name)
    if not cur:
        return
    en = cur["enabled"] if enabled is None else enabled
    ra = cur["requires_approval"] if requires_approval is None else requires_approval
    store.x(
        "INSERT INTO tool_settings(name, enabled, requires_approval, config) VALUES(?,?,?,?) "
        "ON CONFLICT(name) DO UPDATE SET enabled=?, requires_approval=?",
        (name, int(en), int(ra), "{}", int(en), int(ra)),
    )


def schemas(allowed: list[str] | None, enabled_only: bool = True) -> list[dict]:
    st = settings()
    out = []
    for name, meta in st.items():
        if allowed is not None and name not in allowed:
            continue
        if enabled_only and not meta["enabled"]:
            continue
        out.append(meta["schema"])
    return out


def needs_approval(name: str, mode: str) -> bool:
    meta = settings().get(name, {})
    if mode == "never":
        return False
    if mode == "all_tools":
        return True
    return bool(meta.get("requires_approval")) or meta.get("risk") == "high"


# ---------------------------------------------------------------- internals
def _safe_url(url: str) -> tuple[bool, str]:
    try:
        p = urlparse(url)
        if p.scheme not in ("http", "https") or not p.hostname:
            return False, "只支持 http/https 链接"
        host = p.hostname
        if host in ("localhost", "127.0.0.1", "0.0.0.0", "::1"):
            return False, "禁止访问本机地址"
        try:
            infos = socket.getaddrinfo(host, None)
            for info in infos:
                ip = ipaddress.ip_address(info[4][0])
                if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                    return False, "禁止访问内网地址"
        except socket.gaierror:
            pass
        return True, ""
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


def _strip_html(html: str) -> tuple[str, str]:
    title = ""
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    if m:
        title = re.sub(r"\s+", " ", m.group(1)).strip()
    html = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", html)
    text = re.sub(r"(?s)<[^>]+>", " ", html)
    text = (
        text.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<")
        .replace("&gt;", ">").replace("&quot;", '"').replace("&#39;", "'")
    )
    return title, re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]{2,}", " ", text)).strip()


def _demo_web_results(query: str) -> list[dict]:
    return [
        {
            "title": f"{query} · 官方文档（演示数据）",
            "url": "https://example.com/docs",
            "snippet": f"演示模式下未联网，这里展示的是占位结果：关于「{query}」的官方说明页。配置 API Key 后即为真实搜索结果。",
        },
        {
            "title": f"{query} 的实践总结（演示数据）",
            "url": "https://example.com/blog",
            "snippet": f"演示模式占位：社区实践总结，覆盖常见坑与取舍。",
        },
    ]


async def execute(name: str, args: dict, ctx: dict | None = None) -> dict:
    ctx = ctx or {}
    live = bool(config.load().get("api_key")) and not config.load().get("demo_mode")
    try:
        if name == "search_docs":
            hits = rag.search(args.get("query", ""), [args["workspace_id"]] if args.get("workspace_id") else ctx.get("workspaces"), k=4)
            if not hits:
                return {"ok": True, "summary": "知识库未命中相关段落", "hits": [], "citations": []}
            return {
                "ok": True,
                "summary": f"命中 {len(hits)} 段，来自：" + "、".join(dict.fromkeys(h["doc"] for h in hits)),
                "hits": hits,
                "citations": [{"doc": h["doc"], "doc_id": h["doc_id"], "chunk": h["chunk"], "snippet": h["snippet"]} for h in hits],
                "content": rag.context_block(hits),
            }

        if name == "web_search":
            query = args.get("query", "")
            if not live:
                return {"ok": True, "demo": True, "summary": f"演示模式：返回「{query}」的占位结果", "results": _demo_web_results(query)}
            async with httpx.AsyncClient(timeout=12, headers={"User-Agent": UA}, follow_redirects=True) as c:
                r = await c.get("https://html.duckduckgo.com/html/", params={"q": query})
            results = []
            for m in re.finditer(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', r.text, re.S):
                url, title = m.group(1), re.sub(r"<[^>]+>", "", m.group(2))
                results.append({"title": re.sub(r"\s+", " ", title).strip(), "url": url, "snippet": ""})
                if len(results) >= 6:
                    break
            if not results:
                return {"ok": False, "summary": "搜索未返回结果（网络可能受限）", "results": []}
            return {"ok": True, "summary": f"找到 {len(results)} 条结果", "results": results}

        if name == "open_page":
            url = args.get("url", "")
            ok, why = _safe_url(url)
            if not ok:
                return {"ok": False, "summary": f"链接不可访问：{why}"}
            if not live:
                return {
                    "ok": True, "demo": True,
                    "summary": f"演示模式：未真正抓取 {url}",
                    "title": url,
                    "content": "演示模式下不发起真实网络请求。在「设置」里填入 API Key 并关闭演示模式后，这里会返回网页正文。",
                }
            async with httpx.AsyncClient(timeout=15, headers={"User-Agent": UA}, follow_redirects=True) as c:
                r = await c.get(url)
            title, text = _strip_html(r.text)
            return {"ok": True, "summary": f"读取 {title or url}（{len(text)} 字）", "title": title, "url": url, "content": text[:4000], "citations": [{"doc": title or url, "url": url, "snippet": text[:160]}]}

        if name == "calculator":
            expr = str(args.get("expression", ""))
            if not re.fullmatch(r"[0-9\.\+\-\*/%\(\)\s,eE]|sqrt|log|sin|cos|tan|pi|abs|round|min|max", expr.replace("**", "")):
                return {"ok": False, "summary": "表达式包含不支持的字符"}
            val = eval(  # noqa: S307
                expr,
                {"__builtins__": {}},
                {k: getattr(math, k) for k in ("sqrt", "log", "sin", "cos", "tan", "pi", "e", "floor", "ceil")}
                | {"abs": abs, "round": round, "min": min, "max": max},
            )
            return {"ok": True, "summary": f"{expr} = {val}", "value": val}

        if name == "save_note":
            title = args.get("title") or "笔记"
            content = args.get("content") or ""
            texts = rag.split_text(f"# {title}\n\n{content}")
            path = config.UPLOAD_DIR / f"note_{int(__import__('time').time())}.md"
            path.write_text(f"# {title}\n\n{content}", "utf-8")
            doc = store.add_doc("ws_notes", f"{title}.md", len(content), str(path), texts)
            return {"ok": True, "summary": f"已写入笔记《{title}》", "doc_id": doc["id"]}

        if name == "run_python":
            import subprocess
            import sys

            proc = subprocess.run(
                [sys.executable, "-I", "-c", args.get("code", "")],
                capture_output=True, text=True, timeout=6,
            )
            out = (proc.stdout or "") + (("\n[stderr] " + proc.stderr) if proc.stderr else "")
            return {"ok": proc.returncode == 0, "summary": f"退出码 {proc.returncode}", "content": out[:3000]}

        if name == "http_request":
            url = args.get("url", "")
            ok, why = _safe_url(url)
            if not ok:
                return {"ok": False, "summary": f"链接不可访问：{why}"}
            method = (args.get("method") or "GET").upper()
            body = args.get("body") or None
            async with httpx.AsyncClient(timeout=15, headers={"User-Agent": UA}, follow_redirects=True) as c:
                r = await c.request(method, url, content=body)
            return {"ok": r.status_code < 400, "summary": f"{method} {url} → {r.status_code}", "content": r.text[:2000]}

        return {"ok": False, "summary": f"未知工具 {name}"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "summary": f"{name} 执行失败：{exc}"}