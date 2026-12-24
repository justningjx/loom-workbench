"""SQLite 持久层：会话、消息、智能体、团队、知识库、运行事件、审批。"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Iterable

from . import config

DB_PATH = config.DATA_DIR / "loom.db"
_lock = threading.Lock()


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def uid(prefix: str = "id") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY, title TEXT, agent_id TEXT, workspace_id TEXT,
  pinned INTEGER DEFAULT 0, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS messages (
  id TEXT PRIMARY KEY, session_id TEXT, role TEXT, content TEXT,
  meta TEXT, created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_msg_session ON messages(session_id, created_at);
CREATE TABLE IF NOT EXISTS agents (
  id TEXT PRIMARY KEY, name TEXT, emoji TEXT, role TEXT, system_prompt TEXT,
  tools TEXT, model TEXT, builtin INTEGER DEFAULT 0, created_at TEXT
);
CREATE TABLE IF NOT EXISTS crews (
  id TEXT PRIMARY KEY, name TEXT, emoji TEXT, goal TEXT, process TEXT,
  roles TEXT, tasks TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY, crew_id TEXT, session_id TEXT, title TEXT,
  status TEXT, started_at TEXT, finished_at TEXT
);
CREATE TABLE IF NOT EXISTS run_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, seq INTEGER, type TEXT,
  agent TEXT, payload TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS workspaces (
  id TEXT PRIMARY KEY, name TEXT, emoji TEXT, description TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS documents (
  id TEXT PRIMARY KEY, workspace_id TEXT, name TEXT, size INTEGER,
  chunks INTEGER, created_at TEXT, path TEXT
);
CREATE TABLE IF NOT EXISTS chunks (
  id TEXT PRIMARY KEY, document_id TEXT, workspace_id TEXT, idx INTEGER, text TEXT
);
CREATE INDEX IF NOT EXISTS idx_chunk_ws ON chunks(workspace_id);
CREATE TABLE IF NOT EXISTS tool_settings (
  name TEXT PRIMARY KEY, enabled INTEGER, requires_approval INTEGER, config TEXT
);
CREATE TABLE IF NOT EXISTS approvals (
  id TEXT PRIMARY KEY, session_id TEXT, tool TEXT, args TEXT, status TEXT, created_at TEXT
);
"""


def conn() -> sqlite3.Connection:
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


def q(sql: str, args: Iterable[Any] = ()) -> list[dict]:
    with _lock, conn() as c:
        cur = c.execute(sql, tuple(args))
        return [dict(r) for r in cur.fetchall()]


def x(sql: str, args: Iterable[Any] = ()) -> None:
    with _lock, conn() as c:
        c.execute(sql, tuple(args))
        c.commit()


def one(sql: str, args: Iterable[Any] = ()) -> dict | None:
    rows = q(sql, args)
    return rows[0] if rows else None


# ---------------------------------------------------------------- seed
BUILTIN_AGENTS = [
    {
        "id": "atlas",
        "name": "阿衡",
        "emoji": "🧭",
        "role": "总控协调者",
        "system_prompt": (
            "你是阿衡，Loom 工作台的总控智能体。先判断任务类型，再决定自己完成还是拆给团队。"
            "回答结构化、给结论也给依据；引用知识库内容时用 [n] 标注来源。"
        ),
        "tools": ["search_docs", "calculator", "web_search", "open_page"],
        "builtin": 1,
    },
    {
        "id": "scout",
        "name": "阿探",
        "emoji": "🛰️",
        "role": "网络研究员",
        "system_prompt": (
            "你是阿探，负责联网调研。先用 web_search 找线索，再用 open_page 读正文，"
            "最后输出带 URL 的结构化要点，标注信息时效性。"
        ),
        "tools": ["web_search", "open_page", "search_docs"],
        "builtin": 1,
    },
    {
        "id": "forge",
        "name": "阿匠",
        "emoji": "⚒️",
        "role": "工程实现者",
        "system_prompt": (
            "你是阿匠，擅长把需求拆成可运行的技术方案与代码。输出先给方案骨架，再给代码，"
            "代码带注释与运行命令；涉及高风险动作先说明风险。"
        ),
        "tools": ["calculator", "run_python", "search_docs"],
        "builtin": 1,
    },
    {
        "id": "librarian",
        "name": "阿书",
        "emoji": "📚",
        "role": "知识库管家",
        "system_prompt": (
            "你是阿书，只依据检索到的知识库片段回答，找不到就直说不知道。"
            "每条结论后用 [n] 标注来源文档。"
        ),
        "tools": ["search_docs", "save_note"],
        "builtin": 1,
    },
]

BUILTIN_CREWS = [
    {
        "id": "crew_research",
        "name": "竞品调研小队",
        "emoji": "🔭",
        "goal": "在一小时内产出一份可直接汇报的竞品分析，覆盖功能、定价、差异化。",
        "process": "sequential",
        "roles": [
            {
                "id": "r1",
                "name": "小采",
                "emoji": "🔎",
                "role": "信息侦察员",
                "goal": "收集 3 家竞品的一手公开资料并去重",
                "backstory": "做过五年行业分析师，习惯先看一手页面再看二手解读。",
                "tools": ["web_search", "open_page", "search_docs"],
            },
            {
                "id": "r2",
                "name": "小析",
                "emoji": "📐",
                "role": "结构化分析师",
                "goal": "把原始资料整理成可对比的维度矩阵",
                "backstory": "擅长把杂乱信息压成一张表，坚持每个结论都有出处。",
                "tools": ["search_docs", "calculator"],
            },
            {
                "id": "r3",
                "name": "小报",
                "emoji": "✍️",
                "role": "报告撰写者",
                "goal": "输出 800 字以内的决策摘要与三条行动建议",
                "backstory": "给管理层写了六年周报，深知一句废话都是成本。",
                "tools": ["search_docs", "save_note"],
            },
        ],
        "tasks": [
            {"id": "t1", "title": "收集资料", "desc": "检索并阅读竞品公开页面，输出事实清单（含链接）。", "agent": "r1"},
            {"id": "t2", "title": "维度对比", "desc": "基于上一步事实，按功能/定价/目标用户/差异化四维做对比表。", "agent": "r2"},
            {"id": "t3", "title": "决策摘要", "desc": "基于对比结论，写 800 字摘要与三条可执行建议。", "agent": "r3"},
        ],
    },
    {
        "id": "crew_content",
        "name": "内容流水线",
        "emoji": "🎬",
        "goal": "把一个选题变成可直接发布的图文内容包。",
        "process": "sequential",
        "roles": [
            {
                "id": "c1",
                "name": "小策",
                "emoji": "💡",
                "role": "选题策划",
                "goal": "给出 3 个差异化角度并选一个最优",
                "backstory": "做过三年小红书增长，知道什么标题会被点开。",
                "tools": ["search_docs", "web_search"],
            },
            {
                "id": "c2",
                "name": "小稿",
                "emoji": "🖋️",
                "role": "文案撰稿",
                "goal": "写出有具体细节、无空话的正文",
                "backstory": "记者出身，坚持每段都要有一个可验证的事实。",
                "tools": ["search_docs"],
            },
            {
                "id": "c3",
                "name": "小校",
                "emoji": "🧪",
                "role": "事实校对",
                "goal": "逐条核对事实与引用，标出不确定项",
                "backstory": "出版社校对，任何数字都要复算一遍。",
                "tools": ["search_docs", "calculator"],
            },
        ],
        "tasks": [
            {"id": "ct1", "title": "角度策划", "desc": "基于知识库与网络信息，产出 3 个选题角度并选优。", "agent": "c1"},
            {"id": "ct2", "title": "撰写正文", "desc": "按选定角度写 600 字正文，带 3 个小标题。", "agent": "c2"},
            {"id": "ct3", "title": "事实校对", "desc": "核对正文中的数字与引用，输出修改清单。", "agent": "c3"},
        ],
    },
]

BUILTIN_WORKSPACES = [
    {"id": "ws_handbook", "name": "团队手册", "emoji": "🗂️", "description": "协作规范、交付标准、常用口径"},
    {"id": "ws_notes", "name": "随手笔记", "emoji": "📝", "description": "智能体保存的笔记与结论都落在这里"},
]


def init() -> None:
    with _lock, conn() as c:
        c.executescript(SCHEMA)
        c.commit()
    if not one("SELECT id FROM workspaces LIMIT 1"):
        for w in BUILTIN_WORKSPACES:
            x("INSERT INTO workspaces VALUES(?,?,?,?,?)", (w["id"], w["name"], w["emoji"], w["description"], now()))
    if not one("SELECT id FROM agents LIMIT 1"):
        for a in BUILTIN_AGENTS:
            x(
                "INSERT INTO agents VALUES(?,?,?,?,?,?,?,?,?)",
                (a["id"], a["name"], a["emoji"], a["role"], a["system_prompt"],
                 json.dumps(a["tools"], ensure_ascii=False), "", a["builtin"], now()),
            )
    if not one("SELECT id FROM crews LIMIT 1"):
        for c_ in BUILTIN_CREWS:
            x(
                "INSERT INTO crews VALUES(?,?,?,?,?,?,?,?)",
                (c_["id"], c_["name"], c_["emoji"], c_["goal"], c_["process"],
                 json.dumps(c_["roles"], ensure_ascii=False), json.dumps(c_["tasks"], ensure_ascii=False), now()),
            )
    if not one("SELECT id FROM sessions LIMIT 1"):
        sid = uid("ses")
        x("INSERT INTO sessions VALUES(?,?,?,?,?,?,?)", (sid, "欢迎使用 Loom 工作台", "atlas", "ws_handbook", 1, now(), now()))


# ---------------------------------------------------------------- helpers
def create_session(title: str = "新会话", agent_id: str = "atlas", workspace_id: str = "ws_handbook") -> dict:
    sid = uid("ses")
    t = now()
    x("INSERT INTO sessions VALUES(?,?,?,?,?,?,?)", (sid, title[:60], agent_id, workspace_id, 0, t, t))
    return one("SELECT * FROM sessions WHERE id=?", (sid,))


def touch_session(sid: str, title: str | None = None) -> None:
    if title:
        x("UPDATE sessions SET updated_at=?, title=? WHERE id=?", (now(), title[:60], sid))
    else:
        x("UPDATE sessions SET updated_at=? WHERE id=?", (now(), sid))


def add_message(session_id: str, role: str, content: str, meta: dict | None = None) -> dict:
    mid = uid("msg")
    x(
        "INSERT INTO messages VALUES(?,?,?,?,?,?)",
        (mid, session_id, role, content, json.dumps(meta or {}, ensure_ascii=False), now()),
    )
    touch_session(session_id)
    return one("SELECT * FROM messages WHERE id=?", (mid,))


def list_messages(session_id: str) -> list[dict]:
    rows = q("SELECT * FROM messages WHERE session_id=? ORDER BY created_at ASC, rowid ASC", (session_id,))
    for r in rows:
        r["meta"] = json.loads(r["meta"] or "{}")
    return rows


def add_doc(workspace_id: str, name: str, size: int, path: str, texts: list[str]) -> dict:
    did = uid("doc")
    x("INSERT INTO documents VALUES(?,?,?,?,?,?,?)", (did, workspace_id, name, size, len(texts), now(), path))
    for i, t in enumerate(texts):
        x("INSERT INTO chunks VALUES(?,?,?,?,?)", (uid("chk"), did, workspace_id, i, t))
    return one("SELECT * FROM documents WHERE id=?", (did,))


def remove_doc(doc_id: str) -> None:
    x("DELETE FROM chunks WHERE document_id=?", (doc_id,))
    x("DELETE FROM documents WHERE id=?", (doc_id,))


def add_run_event(run_id: str, type_: str, agent: str = "", payload: dict | None = None) -> dict:
    seq = (one("SELECT COALESCE(MAX(seq),0) AS s FROM run_events WHERE run_id=?", (run_id,)) or {"s": 0})["s"] + 1
    x(
        "INSERT INTO run_events(run_id, seq, type, agent, payload, created_at) VALUES(?,?,?,?,?,?)",
        (run_id, seq, type_, agent, json.dumps(payload or {}, ensure_ascii=False), now()),
    )
    return {"seq": seq, "type": type_, "agent": agent, **(payload or {})}