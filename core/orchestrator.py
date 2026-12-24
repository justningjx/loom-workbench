"""编排层：单智能体工具循环 + crewAI 式多角色流水线。"""
from __future__ import annotations

import asyncio
import json
import time
from typing import Awaitable, Callable

from . import config, llm, rag, store, tools

Emit = Callable[[dict], Awaitable[None]]

PENDING: dict[str, asyncio.Future] = {}


def _msg(role: str, content: str, **kw) -> dict:
    m = {"role": role, "content": content}
    m.update(kw)
    return m


def _history(session_id: str, limit: int = 16) -> list[dict]:
    rows = store.list_messages(session_id)[-limit:]
    out = []
    for r in rows:
        if r["role"] not in ("user", "assistant"):
            continue
        text = r["content"] or ""
        if r["role"] == "assistant" and len(text) > 4000:
            text = text[:4000] + "…"
        out.append(_msg(r["role"], text))
    return out


def _system_prompt(agent: dict) -> str:
    return (
        f"{agent.get('system_prompt') or ''}\n\n"
        f"当前日期：{time.strftime('%Y-%m-%d')}。"
        "回答使用 Markdown；先给结论再给依据；引用知识库时在句末用 [n] 标注。"
        "如果信息不足，先调用工具检索，不要编造。"
    )


async def _wait_approval(session_id: str, name: str, label: str, args: dict, risk: str, emit: Emit) -> bool:
    aid = store.uid("apr")
    store.x("INSERT INTO approvals VALUES(?,?,?,?,?,?)", (aid, session_id, name, json.dumps(args, ensure_ascii=False), "pending", store.now()))
    fut: asyncio.Future = asyncio.get_running_loop().create_future()
    PENDING[aid] = fut
    await emit({"type": "approval", "approval_id": aid, "name": name, "label": label, "args": args, "risk": risk})
    try:
        decision = await asyncio.wait_for(fut, timeout=300)
    except asyncio.TimeoutError:
        decision = "deny"
    finally:
        PENDING.pop(aid, None)
        store.x("UPDATE approvals SET status=? WHERE id=?", (decision, aid))
    return decision == "allow"


def resolve_approval(aid: str, allow: bool, remember: bool = False) -> bool:
    fut = PENDING.get(aid)
    if not fut or fut.done():
        return False
    fut.set_result("allow" if allow else "deny")
    if remember and allow:
        row = store.one("SELECT tool FROM approvals WHERE id=?", (aid,))
        if row:
            tools.update(row["tool"], requires_approval=False)
    return True


async def _agent_loop(
    messages: list[dict],
    allowed: list[str] | None,
    meta: dict,
    emit: Emit,
    session_id: str,
    model: str | None = None,
) -> dict:
    cfg = config.load()
    tool_schemas = tools.schemas(allowed)
    st = tools.settings()
    citations: list[dict] = []
    used: list[str] = []
    final_text = ""
    for step in range(int(cfg.get("max_steps", 6))):
        content = ""
        calls: list[dict] = []
        async for ev in llm.stream(messages, tool_schemas, model=model, meta=meta):
            if ev["type"] == "token":
                content += ev["text"]
                if ev["text"]:
                    await emit({"type": "token", "text": ev["text"]})
            elif ev["type"] == "final":
                content = ev["content"] or content
                calls = ev.get("tool_calls") or []
        if not calls:
            final_text = content
            break
        assistant_msg = _msg("assistant", content or "")
        assistant_msg["tool_calls"] = [
            {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}}
            for c in calls
        ]
        messages.append(assistant_msg)
        for c in calls:
            name = c["name"]
            try:
                args = json.loads(c["arguments"] or "{}")
            except json.JSONDecodeError:
                args = {}
            label = st.get(name, {}).get("label", name)
            await emit({"type": "tool_call", "call_id": c["id"], "name": name, "label": label, "args": args})
            if name not in st or not st[name]["enabled"]:
                result = {"ok": False, "summary": f"工具 {label} 未启用"}
            elif tools.needs_approval(name, cfg.get("approval_mode", "high_risk")):
                ok = await _wait_approval(session_id, name, label, args, st[name].get("risk", "low"), emit)
                if not ok:
                    result = {"ok": False, "summary": "用户拒绝了这次调用"}
                else:
                    result = await tools.execute(name, args, {"workspaces": [meta.get("workspace_id")] if meta.get("workspace_id") else None})
            else:
                result = await tools.execute(name, args, {"workspaces": [meta.get("workspace_id")] if meta.get("workspace_id") else None})
            used.append(name)
            for cit in result.get("citations") or []:
                if cit not in citations:
                    citations.append(cit)
            await emit({
                "type": "tool_result", "call_id": c["id"], "name": name, "label": label,
                "ok": result.get("ok"), "summary": result.get("summary", ""),
                "content": (result.get("content") or "")[:2500],
                "results": result.get("results"), "demo": result.get("demo", False),
            })
            messages.append(_msg("tool", result.get("content") or result.get("summary", ""), tool_call_id=c["id"], name=name))
    return {"content": final_text, "citations": citations, "tools_used": list(dict.fromkeys(used))}


async def run_agent(session: dict, agent: dict, text: str, emit: Emit) -> dict:
    cfg = config.load()
    ws = session.get("workspace_id")
    await emit({"type": "start", "agent": {"id": agent["id"], "name": agent["name"], "emoji": agent["emoji"], "role": agent["role"]}})

    messages: list[dict] = [_msg("system", _system_prompt(agent) + ("\n\n你会收到来自团队知识库的参考资料，并可继续调用检索工具。" if ws else ""))]
    messages += _history(session["id"])
    messages.append(_msg("user", text))

    hits = rag.search(text, [ws] if ws else None, k=3) if ws else []
    if hits:
        messages.append(_msg("system", rag.context_block(hits)))
        await emit({"type": "context", "hits": hits})

    allowed = json.loads(agent.get("tools") or "[]") or None
    result = await _agent_loop(messages, allowed, {"name": agent["name"], "role": agent["role"], "workspace_id": ws}, emit, session["id"], agent.get("model") or None)

    meta = {
        "agent": {"id": agent["id"], "name": agent["name"], "emoji": agent["emoji"]},
        "citations": result["citations"],
        "tools_used": result["tools_used"],
        "demo": not llm.live(),
        "hits": hits,
    }
    saved = store.add_message(session["id"], "assistant", result["content"], meta)
    if session.get("title") in ("新会话", "欢迎来到 Loom"):
        store.touch_session(session["id"], text.strip().splitlines()[0][:30] or "新会话")
    await emit({"type": "done", "message": {**saved, "meta": meta}})
    return result


async def run_crew(crew: dict, inputs: str, session: dict, emit: Emit) -> dict:
    roles = json.loads(crew.get("roles") or "[]")
    tasks = json.loads(crew.get("tasks") or "[]")
    role_map = {r["id"]: r for r in roles}
    run_id = store.uid("run")
    store.x("INSERT INTO runs VALUES(?,?,?,?,?,?,?)", (run_id, crew["id"], session["id"], f"{crew['name']} · 第{int(time.time()) % 1000}次", "running", store.now(), ""))
    await emit({"type": "crew_start", "run_id": run_id, "crew": {"id": crew["id"], "name": crew["name"], "emoji": crew["emoji"]}, "tasks": tasks, "roles": roles})
    store.add_run_event(run_id, "crew_start", payload={"inputs": inputs})

    outputs: list[dict] = []
    for i, task in enumerate(tasks):
        role = role_map.get(task.get("agent"))
        if not role:
            continue
        await emit({"type": "task_start", "task": task, "agent": role, "index": i})
        store.add_run_event(run_id, "task_start", agent=role["name"], payload={"task": task.get("title")})
        sys_prompt = (
            f"你是 {role['name']}，团队中的{role['role']}。\n目标：{role['goal']}。\n背景：{role.get('backstory','')}\n"
            f"你所在团队「{crew['name']}」的目标：{crew['goal']}\n"
            "只交付本任务的成果，不要复述别人的话；结论具体、可执行、有出处。"
        )
        prior = "\n\n".join(f"【{o['role']}】{o['text'][:1500]}" for o in outputs)
        user_content = (
            f"团队总目标：{crew['goal']}\n用户输入：{inputs}\n\n"
            f"你的任务：{task['title']} — {task.get('desc','')}\n\n"
            f"前序成员产出：\n{prior or '（你是第一位，无需参考）'}"
        )
        messages = [_msg("system", sys_prompt), _msg("user", user_content)]
        hits = rag.search(task.get("title", "") + " " + inputs, [session.get("workspace_id")] if session.get("workspace_id") else None, k=2)
        if hits:
            messages.insert(1, _msg("system", rag.context_block(hits)))
        allowed = role.get("tools") or None

        async def relay(ev: dict, role=role) -> None:
            if ev["type"] == "token":
                await emit({"type": "agent_token", "agent": role["name"], "text": ev["text"]})
            elif ev["type"] in ("tool_call", "tool_result", "approval"):
                await emit({**ev, "agent": role["name"]})

        result = await _agent_loop(messages, allowed, {"name": role["name"], "role": role["role"], "task": task["title"], "workspace_id": session.get("workspace_id")}, relay, session["id"])
        outputs.append({"role": role["name"], "emoji": role["emoji"], "task": task["title"], "text": result["content"], "citations": result["citations"]})
        await emit({"type": "task_done", "task": task, "agent": role, "content": result["content"], "citations": result["citations"]})
        store.add_run_event(run_id, "task_done", agent=role["name"], payload={"content": result["content"][:2000]})

    summary_parts = [f"## {crew['emoji']} {crew['name']} · 运行完成\n", f"**总目标**：{crew['goal']}\n"]
    for o in outputs:
        summary_parts.append(f"### {o['emoji']} {o['role']} — {o['task']}\n{o['text']}\n")
    summary = "\n".join(summary_parts)
    meta = {
        "kind": "crew",
        "run_id": run_id,
        "crew": {"id": crew["id"], "name": crew["name"], "emoji": crew["emoji"]},
        "steps": [{"role": o["role"], "emoji": o["emoji"], "task": o["task"]} for o in outputs],
        "demo": not llm.live(),
    }
    saved = store.add_message(session["id"], "assistant", summary, meta)
    store.x("UPDATE runs SET status='done', finished_at=? WHERE id=?", (store.now(), run_id))
    store.add_run_event(run_id, "crew_done", payload={"summary": summary[:1000]})
    await emit({"type": "crew_done", "run_id": run_id, "message": {**saved, "meta": meta}})
    return {"content": summary}


async def suggest_title(session_id: str, text: str) -> None:
    try:
        title = await llm.complete([
            {"role": "system", "content": "用不超过 12 个汉字概括用户意图，只输出标题本身。"},
            {"role": "user", "content": text[:500]},
        ], max_tokens=32)
        if title:
            store.touch_session(session_id, title.strip().strip("《》\"' ")[:24])
    except Exception:  # noqa: BLE001
        pass