"""Loom · FastAPI 应用入口（REST + SSE）。"""
from __future__ import annotations

import asyncio
import json
import re
import shutil
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from core import config, llm, orchestrator, rag, store, tools

BASE = Path(__file__).resolve().parent
WEB = BASE / "web"

store.init()
from core import seed as seed_mod

seed_mod.run()

app = FastAPI(title="Loom 工作台", version="1.0.0", docs_url="/api/docs")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def sse(ev: dict) -> str:
    return f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"


def stream_of(worker) -> StreamingResponse:
    """把「拿队列里的进度事件」包装成 SSE 响应。"""

    async def gen():
        q: asyncio.Queue = asyncio.Queue()

        async def emit(ev: dict) -> None:
            await q.put(ev)

        task = asyncio.create_task(worker(emit))
        try:
            while True:
                ev = await q.get()
                yield sse(ev)
                if ev.get("type") in ("done", "error", "crew_done"):
                    break
            await task
        except asyncio.CancelledError:
            task.cancel()
            raise
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )


# ---------------------------------------------------------------- 基础
@app.get("/api/health")
async def health() -> dict:
    return {"ok": True, "version": "1.0.0", "live": llm.live()}


@app.get("/api/bootstrap")
async def bootstrap() -> dict:
    sessions = store.q("SELECT * FROM sessions ORDER BY pinned DESC, updated_at DESC LIMIT 60")
    for s in sessions:
        last = store.one("SELECT content, created_at FROM messages WHERE session_id=? ORDER BY rowid DESC LIMIT 1", (s["id"],))
        s["preview"] = re.sub(r"[#*`>\-]{1,}", " ", (last or {}).get("content", "") or "")[:60]
        s["count"] = (store.one("SELECT COUNT(*) AS c FROM messages WHERE session_id=?", (s["id"],)) or {"c": 0})["c"]
    agents = store.q("SELECT * FROM agents ORDER BY builtin DESC, created_at ASC")
    for a in agents:
        a["tools"] = json.loads(a["tools"] or "[]")
    crews = store.q("SELECT * FROM crews ORDER BY created_at ASC")
    for c in crews:
        c["roles"] = json.loads(c["roles"] or "[]")
        c["tasks"] = json.loads(c["tasks"] or "[]")
    workspaces = store.q("SELECT * FROM workspaces ORDER BY created_at ASC")
    for w in workspaces:
        w["docs"] = (store.one("SELECT COUNT(*) AS c FROM documents WHERE workspace_id=?", (w["id"],)) or {"c": 0})["c"]
        w["chunks"] = (store.one("SELECT COUNT(*) AS c FROM chunks WHERE workspace_id=?", (w["id"],)) or {"c": 0})["c"]
    st = tools.settings()
    return {
        "config": config.public(),
        "sessions": sessions,
        "agents": agents,
        "crews": crews,
        "workspaces": workspaces,
        "tools": st,
        "stats": {
            "sessions": len(sessions),
            "messages": (store.one("SELECT COUNT(*) AS c FROM messages") or {"c": 0})["c"],
            "docs": (store.one("SELECT COUNT(*) AS c FROM documents") or {"c": 0})["c"],
            "tools": sum(1 for t in st.values() if t["enabled"]),
        },
    }


# ---------------------------------------------------------------- 会话
class SessionIn(BaseModel):
    title: str = "新会话"
    agent_id: str = "atlas"
    workspace_id: str = "ws_handbook"


@app.post("/api/sessions")
async def create_session(body: SessionIn) -> dict:
    return store.create_session(body.title, body.agent_id, body.workspace_id)


@app.patch("/api/sessions/{sid}")
async def patch_session(sid: str, body: dict) -> dict:
    if "title" in body:
        store.x("UPDATE sessions SET title=? WHERE id=?", (str(body["title"])[:60], sid))
    if "pinned" in body:
        store.x("UPDATE sessions SET pinned=? WHERE id=?", (int(bool(body["pinned"])), sid))
    if "agent_id" in body:
        store.x("UPDATE sessions SET agent_id=? WHERE id=?", (body["agent_id"], sid))
    if "workspace_id" in body:
        store.x("UPDATE sessions SET workspace_id=? WHERE id=?", (body["workspace_id"], sid))
    return store.one("SELECT * FROM sessions WHERE id=?", (sid,)) or {}


@app.delete("/api/sessions/{sid}")
async def delete_session(sid: str) -> dict:
    store.x("DELETE FROM messages WHERE session_id=?", (sid,))
    store.x("DELETE FROM sessions WHERE id=?", (sid,))
    return {"ok": True}


@app.get("/api/sessions/{sid}")
async def get_session(sid: str) -> dict:
    session = store.one("SELECT * FROM sessions WHERE id=?", (sid,))
    if not session:
        raise HTTPException(404, "session not found")
    return {"session": session, "messages": store.list_messages(sid)}


# ---------------------------------------------------------------- 对话
class ChatIn(BaseModel):
    session_id: str
    text: str
    agent_id: str | None = None


@app.post("/api/chat")
async def chat(body: ChatIn):
    session = store.one("SELECT * FROM sessions WHERE id=?", (body.session_id,))
    if not session:
        session = store.create_session(body.text[:24] or "新会话")
    if body.agent_id:
        store.x("UPDATE sessions SET agent_id=? WHERE id=?", (body.agent_id, session["id"]))
        session = store.one("SELECT * FROM sessions WHERE id=?", (session["id"],))
    agent = store.one("SELECT * FROM agents WHERE id=?", (session["agent_id"] or "atlas",)) or store.one("SELECT * FROM agents LIMIT 1")
    agent["tools"] = json.dumps(agent.get("tools") if isinstance(agent.get("tools"), list) else json.loads(agent["tools"] or "[]"))
    user_msg = store.add_message(session["id"], "user", body.text)

    async def worker(emit):
        await emit({"type": "saved_user", "message": user_msg})
        try:
            await orchestrator.run_agent(session, agent, body.text, emit)
        except Exception as exc:  # noqa: BLE001
            await emit({"type": "error", "message": f"运行失败：{exc}"})

    return stream_of(worker)


# ---------------------------------------------------------------- 智能体
class AgentIn(BaseModel):
    id: str | None = None
    name: str
    emoji: str = "🤖"
    role: str = "助手"
    system_prompt: str = ""
    tools: list[str] = []
    model: str = ""


@app.post("/api/agents")
async def create_agent(body: AgentIn) -> dict:
    aid = body.id or store.uid("agt")
    store.x(
        "INSERT INTO agents VALUES(?,?,?,?,?,?,?,?,?)",
        (aid, body.name, body.emoji, body.role, body.system_prompt, json.dumps(body.tools, ensure_ascii=False), body.model, 0, store.now()),
    )
    return store.one("SELECT * FROM agents WHERE id=?", (aid,))


@app.put("/api/agents/{aid}")
async def update_agent(aid: str, body: AgentIn) -> dict:
    store.x(
        "UPDATE agents SET name=?, emoji=?, role=?, system_prompt=?, tools=?, model=? WHERE id=?",
        (body.name, body.emoji, body.role, body.system_prompt, json.dumps(body.tools, ensure_ascii=False), body.model, aid),
    )
    return store.one("SELECT * FROM agents WHERE id=?", (aid,))


@app.delete("/api/agents/{aid}")
async def delete_agent(aid: str) -> dict:
    row = store.one("SELECT builtin FROM agents WHERE id=?", (aid,))
    if row and row["builtin"]:
        raise HTTPException(400, "内置智能体不可删除")
    store.x("DELETE FROM agents WHERE id=?", (aid,))
    return {"ok": True}


# ---------------------------------------------------------------- 团队
class CrewIn(BaseModel):
    id: str | None = None
    name: str
    emoji: str = "🧩"
    goal: str = ""
    process: str = "sequential"
    roles: list[dict] = []
    tasks: list[dict] = []


@app.post("/api/crews")
async def create_crew(body: CrewIn) -> dict:
    cid = body.id or store.uid("crew")
    store.x(
        "INSERT INTO crews VALUES(?,?,?,?,?,?,?,?)",
        (cid, body.name, body.emoji, body.goal, body.process,
         json.dumps(body.roles, ensure_ascii=False), json.dumps(body.tasks, ensure_ascii=False), store.now()),
    )
    return store.one("SELECT * FROM crews WHERE id=?", (cid,))


@app.put("/api/crews/{cid}")
async def update_crew(cid: str, body: CrewIn) -> dict:
    store.x(
        "UPDATE crews SET name=?, emoji=?, goal=?, process=?, roles=?, tasks=? WHERE id=?",
        (body.name, body.emoji, body.goal, body.process,
         json.dumps(body.roles, ensure_ascii=False), json.dumps(body.tasks, ensure_ascii=False), cid),
    )
    return store.one("SELECT * FROM crews WHERE id=?", (cid,))


@app.delete("/api/crews/{cid}")
async def delete_crew(cid: str) -> dict:
    store.x("DELETE FROM crews WHERE id=?", (cid,))
    return {"ok": True}


class CrewRunIn(BaseModel):
    session_id: str | None = None
    inputs: str


@app.post("/api/crews/{cid}/run")
async def run_crew(cid: str, body: CrewRunIn):
    crew = store.one("SELECT * FROM crews WHERE id=?", (cid,))
    if not crew:
        raise HTTPException(404, "crew not found")
    session = store.one("SELECT * FROM sessions WHERE id=?", (body.session_id or "",)) or store.create_session(f"{crew['name']}", "atlas", "ws_handbook")
    store.add_message(session["id"], "user", f"【{crew['name']}】{body.inputs}")
    store.touch_session(session["id"], f"{crew['name']} · {body.inputs[:16]}")

    async def worker(emit):
        try:
            await orchestrator.run_crew(crew, body.inputs, session, emit)
        except Exception as exc:  # noqa: BLE001
            await emit({"type": "error", "message": f"运行失败：{exc}"})

    return stream_of(worker)


@app.get("/api/runs/{rid}")
async def get_run(rid: str) -> dict:
    run = store.one("SELECT * FROM runs WHERE id=?", (rid,))
    if not run:
        raise HTTPException(404, "run not found")
    return {"run": run, "events": store.q("SELECT * FROM run_events WHERE run_id=? ORDER BY seq", (rid,))}


# ---------------------------------------------------------------- 知识库
@app.post("/api/workspaces")
async def create_workspace(body: dict) -> dict:
    wid = store.uid("ws")
    store.x("INSERT INTO workspaces VALUES(?,?,?,?,?)", (wid, body.get("name", "新空间"), body.get("emoji", "📁"), body.get("description", ""), store.now()))
    return store.one("SELECT * FROM workspaces WHERE id=?", (wid,))


@app.delete("/api/workspaces/{wid}")
async def delete_workspace(wid: str) -> dict:
    docs = store.q("SELECT id FROM documents WHERE workspace_id=?", (wid,))
    for d in docs:
        store.remove_doc(d["id"])
    store.x("DELETE FROM workspaces WHERE id=?", (wid,))
    return {"ok": True}


@app.get("/api/workspaces/{wid}/documents")
async def list_docs(wid: str) -> dict:
    return {"documents": store.q("SELECT * FROM documents WHERE workspace_id=? ORDER BY created_at DESC", (wid,))}


@app.post("/api/workspaces/{wid}/documents")
async def upload_docs(wid: str, files: list[UploadFile] = File(...)) -> dict:
    if not store.one("SELECT id FROM workspaces WHERE id=?", (wid,)):
        raise HTTPException(404, "workspace not found")
    saved = []
    for f in files:
        raw = await f.read()
        if len(raw) > 25 * 1024 * 1024:
            raise HTTPException(413, f"{f.filename} 超过 25MB")
        safe = Path(f.filename or "doc.txt").name
        dest = config.UPLOAD_DIR / f"{store.uid('f')}_{safe}"
        dest.write_bytes(raw)
        text = rag.read_file(dest)
        texts = rag.split_text(text)
        if not texts:
            saved.append({"name": safe, "chunks": 0, "error": "未解析到文本"})
            continue
        doc = store.add_doc(wid, safe, len(raw), str(dest), texts)
        saved.append({"id": doc["id"], "name": doc["name"], "chunks": doc["chunks"]})
    return {"ok": True, "documents": saved}


@app.delete("/api/documents/{did}")
async def delete_doc(did: str) -> dict:
    store.remove_doc(did)
    return {"ok": True}


class SearchIn(BaseModel):
    query: str
    workspace_id: str | None = None
    k: int = 4


@app.post("/api/search")
async def search(body: SearchIn) -> dict:
    hits = rag.search(body.query, [body.workspace_id] if body.workspace_id else None, body.k)
    return {"hits": hits}


# ---------------------------------------------------------------- 工具与设置
@app.get("/api/tools")
async def list_tools() -> dict:
    return {"tools": tools.settings()}


@app.patch("/api/tools/{name}")
async def patch_tool(name: str, body: dict) -> dict:
    if name not in tools.REGISTRY:
        raise HTTPException(404, "tool not found")
    tools.update(name, body.get("enabled"), body.get("requires_approval"))
    return {"tools": tools.settings()}


@app.get("/api/settings")
async def get_settings() -> dict:
    return {"config": config.public()}


@app.put("/api/settings")
async def put_settings(body: dict) -> dict:
    cfg = config.save(body)
    return {"config": config.public(cfg)}


@app.post("/api/settings/test")
async def test_settings() -> dict:
    return await llm.test_connection()


class ApprovalIn(BaseModel):
    allow: bool
    remember: bool = False


@app.post("/api/approvals/{aid}")
async def approve(aid: str, body: ApprovalIn) -> dict:
    ok = orchestrator.resolve_approval(aid, body.allow, body.remember)
    if not ok:
        raise HTTPException(410, "审批已失效")
    return {"ok": True}


# ---------------------------------------------------------------- 静态资源
app.mount("/assets", StaticFiles(directory=WEB), name="assets")


@app.get("/")
async def index():
    resp = FileResponse(WEB / "index.html")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.get("/manifest.webmanifest")
async def manifest():
    return FileResponse(WEB / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/sw.js")
async def sw():
    return FileResponse(WEB / "sw.js", media_type="application/javascript")


@app.exception_handler(404)
async def not_found(request, exc):  # noqa: ANN001
    if request.url.path.startswith("/api"):
        return JSONResponse({"detail": "not found"}, status_code=404)
    return FileResponse(WEB / "index.html")