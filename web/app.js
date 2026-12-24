/* ============================================================
   Loom · 前端应用（原生 ES Module，无构建步骤）
   ============================================================ */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s = "") => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtTime = (iso) => {
  if (!iso) return "";
  const d = new Date(iso.length <= 19 ? iso.replace(" ", "T") : iso);
  const diff = (Date.now() - d.getTime()) / 1000;
  if (diff < 60) return "刚刚";
  if (diff < 3600) return `${Math.floor(diff / 60)}m`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h`;
  return `${d.getMonth() + 1}/${d.getDate()}`;
};

const state = {
  cfg: {}, live: false,
  sessions: [], agents: [], crews: [], workspaces: [], tools: {}, stats: {},
  view: "chat", current: null, messages: [],
  crewId: null, wsId: null,
  streaming: false, abort: null,
  filter: "",
};

/* ------------------------------------------------------------ API */
async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: opts.body instanceof FormData ? {} : { "Content-Type": "application/json" },
    ...opts,
    body: opts.body instanceof FormData ? opts.body : opts.body ? JSON.stringify(opts.body) : undefined,
  });
  if (!res.ok) {
    let msg = res.statusText;
    try { msg = (await res.json()).detail || msg; } catch {}
    throw new Error(msg);
  }
  return res.json();
}

function toast(msg, err = false) {
  const el = document.createElement("div");
  el.className = "toast" + (err ? " err" : "");
  el.textContent = msg;
  $("#toasts").appendChild(el);
  setTimeout(() => { el.style.opacity = "0"; el.style.transition = "opacity .3s"; setTimeout(() => el.remove(), 300); }, 2600);
}

/* ------------------------------------------------------------ Markdown */
function inline(t) {
  return t
    .replace(/`([^`\n]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>")
    .replace(/\[([^\]\n]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
    .replace(/\[(\d{1,2})\]/g, '<span class="cite" title="引用来源">$1</span>');
}

function md(src = "") {
  const codeBlocks = [];
  let s = String(src).replace(/```([a-zA-Z0-9+#-]*)\n?([\s\S]*?)```/g, (m, lang, code) => {
    codeBlocks.push(`<pre><code>${esc(code.replace(/\n$/, ""))}</code></pre>`);
    return `\u0000CODE${codeBlocks.length - 1}\u0000`;
  });
  s = esc(s);
  const lines = s.split("\n");
  const out = [];
  let i = 0;
  const isTableSep = (l) => /^\s*\|?[\s:-]+\|[\s:|-]*$/.test(l) && l.includes("-");
  while (i < lines.length) {
    const line = lines[i];
    if (/^\u0000CODE\d+\u0000\s*$/.test(line.trim())) {
      out.push(codeBlocks[+line.trim().match(/\d+/)[0]]);
      i++; continue;
    }
    if (!line.trim()) { i++; continue; }
    const h = line.match(/^(#{1,4})\s+(.*)$/);
    if (h) { out.push(`<h${h[1].length}>${inline(h[2])}</h${h[1].length}>`); i++; continue; }
    if (/^(-{3,}|\*{3,})$/.test(line.trim())) { out.push("<hr/>"); i++; continue; }
    if (/^(>|&gt;)\s?/.test(line)) {
      const buf = [];
      while (i < lines.length && /^(>|&gt;)\s?/.test(lines[i])) { buf.push(lines[i].replace(/^(>|&gt;)\s?/, "")); i++; }
      out.push(`<blockquote>${inline(buf.join("<br/>"))}</blockquote>`);
      continue;
    }
    if (/^\s*([-*+]|\d+\.)\s+/.test(line)) {
      const ordered = /^\s*\d+\.\s+/.test(line);
      const buf = [];
      while (i < lines.length && /^\s*([-*+]|\d+\.)\s+/.test(lines[i])) {
        buf.push(`<li>${inline(lines[i].replace(/^\s*([-*+]|\d+\.)\s+/, ""))}</li>`);
        i++;
      }
      out.push(ordered ? `<ol>${buf.join("")}</ol>` : `<ul>${buf.join("")}</ul>`);
      continue;
    }
    if (line.includes("|") && i + 1 < lines.length && isTableSep(lines[i + 1])) {
      const cells = (l) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      const head = cells(line);
      i += 2;
      const rows = [];
      while (i < lines.length && lines[i].includes("|") && lines[i].trim()) { rows.push(cells(lines[i])); i++; }
      out.push(
        `<table><thead><tr>${head.map((c) => `<th>${inline(c)}</th>`).join("")}</tr></thead>` +
        `<tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`
      );
      continue;
    }
    const buf = [];
    while (i < lines.length && lines[i].trim() && !/^(#{1,4}\s|>|&gt;|\s*([-*+]|\d+\.)\s)/.test(lines[i]) && !/^\u0000CODE/.test(lines[i])) {
      buf.push(lines[i]); i++;
    }
    out.push(`<p>${inline(buf.join("<br/>"))}</p>`);
  }
  return out.join("\n");
}

/* ------------------------------------------------------------ 引导 */
async function boot() {
  applyTheme(localStorage.getItem("loom-theme") || "light");
  await refresh();
  const last = localStorage.getItem("loom-session");
  if (last && state.sessions.some((s) => s.id === last)) await openSession(last, true);
  route(location.hash.replace("#/", "") || "chat", true);
}

async function refresh() {
  const b = await api("/api/bootstrap");
  Object.assign(state, {
    cfg: b.config, live: b.config.live, sessions: b.sessions, agents: b.agents,
    crews: b.crews, workspaces: b.workspaces, tools: b.tools, stats: b.stats,
  });
  const pill = $("#modePill");
  pill.classList.toggle("live", state.live);
  $("#modeText").textContent = state.live ? `已连接 · ${state.cfg.model}` : "演示模式";
  updateChips();
  renderPanel();
}

function updateChips() {
  const agent = state.agents.find((a) => a.id === (state.current?.agent_id || "atlas")) || state.agents[0];
  $("#agentChip").innerHTML = `${agent?.emoji || "🤖"} ${esc(agent?.name || "智能体")}`;
  const ws = state.workspaces.find((w) => w.id === (state.current?.workspace_id || state.workspaces[0]?.id));
  $("#wsChip").innerHTML = `${ws?.emoji || "📁"} ${esc(ws?.name || "选择知识空间")}`;
  $("#modelChip").innerHTML = state.live ? esc(state.cfg.model) : "演示模式";
}

/* ------------------------------------------------------------ 路由 */
function route(view, silent = false) {
  if (!["chat", "crew", "knowledge", "tools", "settings"].includes(view)) view = "chat";
  state.view = view;
  $$(".rail-btn").forEach((b) => b.classList.toggle("active", b.dataset.nav === view));
  $("#panel").style.display = ["tools", "settings"].includes(view) ? "none" : "";
  $("#app").classList.toggle("no-panel", ["tools", "settings"].includes(view));
  $("#composerWrap").style.display = view === "chat" ? "" : "none";
  if (!silent) history.replaceState(null, "", `#/${view}`);
  renderPanel();
  renderView();
}

$$(".rail-btn").forEach((btn) => btn.addEventListener("click", () => {
  if (!btn.dataset.nav) return;
  if (btn.dataset.nav === "chat" && state.view === "chat") return;
  route(btn.dataset.nav);
}));
window.addEventListener("hashchange", () => route(location.hash.replace("#/", "") || "chat", true));

/* ------------------------------------------------------------ 列表面板 */
function renderPanel() {
  const list = $("#panelList");
  const titles = { chat: "对话", crew: "团队", knowledge: "知识库", tools: "工具", settings: "设置" };
  $("#panelTitle").textContent = titles[state.view] || "";
  $("#panelSearchWrap").style.display = ["chat", "crew"].includes(state.view) ? "" : "none";
  $("#panelSearch").placeholder = state.view === "crew" ? "搜索团队" : "搜索会话";
  $("#panelNew").style.display = ["chat", "crew", "knowledge"].includes(state.view) ? "grid" : "none";
  $("#panelNew").title = state.view === "crew" ? "新建团队" : state.view === "knowledge" ? "新建知识空间" : "新建会话";

  if (state.view === "chat") {
    const kw = state.filter.trim().toLowerCase();
    const list_ = state.sessions.filter((s) => !kw || (s.title || "").toLowerCase().includes(kw) || (s.preview || "").toLowerCase().includes(kw));
    const pinned = list_.filter((s) => s.pinned), others = list_.filter((s) => !s.pinned);
    const item = (s) => `
      <div class="p-item ${state.current?.id === s.id ? "active" : ""}" data-sid="${s.id}">
        <div class="p-ico">${s.pinned ? "📌" : "💬"}</div>
        <div class="p-main">
          <div class="p-title">${esc(s.title || "新会话")}</div>
          <div class="p-sub">${esc(s.preview || "还没有消息")} · ${fmtTime(s.updated_at)}</div>
        </div>
        <button class="icon-btn del" data-del="${s.id}" title="删除"><svg><use href="#i-trash"/></svg></button>
      </div>`;
    list.innerHTML = (!list_.length ? `<div class="empty-note">还没有会话。<br/>点右上角 + 开一个。</div>` : "")
      + (pinned.length ? `<div class="panel-group">置顶</div>${pinned.map(item).join("")}` : "")
      + (others.length ? `<div class="panel-group">最近</div>${others.map(item).join("")}` : "");
    $$(".p-item", list).forEach((el) => el.addEventListener("click", (e) => {
      if (e.target.closest("[data-del]")) return;
      openSession(el.dataset.sid);
      if (window.innerWidth <= 980) $("#panel").classList.remove("open");
    }));
    $$("[data-del]", list).forEach((el) => el.addEventListener("click", async () => {
      if (!confirm("删除这个会话？")) return;
      await api(`/api/sessions/${el.dataset.del}`, { method: "DELETE" });
      if (state.current?.id === el.dataset.del) { state.current = null; state.messages = []; }
      await refresh(); renderView();
    }));
  } else if (state.view === "crew") {
    list.innerHTML = state.crews.map((c) => `
      <div class="p-item ${state.crewId === c.id ? "active" : ""}" data-cid="${c.id}">
        <div class="p-ico">${c.emoji}</div>
        <div class="p-main"><div class="p-title">${esc(c.name)}</div><div class="p-sub">${c.roles.length} 个角色 · ${c.tasks.length} 个任务</div></div>
      </div>`).join("") || `<div class="empty-note">还没有团队。</div>`;
    $$("[data-cid]", list).forEach((el) => el.addEventListener("click", () => { state.crewId = el.dataset.cid; renderPanel(); renderView(); }));
  } else if (state.view === "knowledge") {
    list.innerHTML = state.workspaces.map((w) => `
      <div class="p-item ${state.wsId === w.id ? "active" : ""}" data-wid="${w.id}">
        <div class="p-ico">${w.emoji}</div>
        <div class="p-main"><div class="p-title">${esc(w.name)}</div><div class="p-sub">${w.docs} 篇 · ${w.chunks} 段</div></div>
      </div>`).join("");
    $$("[data-wid]", list).forEach((el) => el.addEventListener("click", () => { state.wsId = el.dataset.wid; renderPanel(); renderView(); }));
  }
  $("#panelFoot").innerHTML = `<span>${state.stats.messages || 0} 条消息 · ${state.stats.docs || 0} 篇文档</span><span>v1.0</span>`;
}

$("#panelSearch").addEventListener("input", (e) => { state.filter = e.target.value; renderPanel(); });
$("#panelNew").addEventListener("click", () => {
  if (state.view === "crew") return openCrewModal();
  if (state.view === "knowledge") return openWsModal();
  newSession();
});
$("#menuBtn").addEventListener("click", () => $("#panel").classList.toggle("open"));
$("#themeBtn").addEventListener("click", () => {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  applyTheme(next); localStorage.setItem("loom-theme", next);
});
function applyTheme(t) {
  document.documentElement.dataset.theme = t;
  document.querySelector('meta[name="theme-color"]').setAttribute("content", t === "dark" ? "#0e0f12" : "#f5f4f0");
  $("#themeBtn").innerHTML = `<svg><use href="#${t === "dark" ? "i-spark" : "i-moon"}"/></svg>`;
}

/* ------------------------------------------------------------ 对话视图 */
async function newSession() {
  const s = await api("/api/sessions", { method: "POST", body: { title: "新会话", agent_id: "atlas", workspace_id: state.wsId || "ws_handbook" } });
  state.current = s; state.messages = [];
  localStorage.setItem("loom-session", s.id);
  await refresh(); renderView(); $("#input").focus();
}

async function openSession(sid, silent = false) {
  const data = await api(`/api/sessions/${sid}`);
  state.current = data.session; state.messages = data.messages;
  localStorage.setItem("loom-session", sid);
  if (!silent) { renderPanel(); renderView(); }
}

function renderView() {
  const el = $("#view");
  const subs = {
    chat: "与智能体一起把任务做完",
    crew: "多角色分工，按任务顺序接力交付",
    knowledge: "本地 BM25 检索，回答带出处",
    tools: "开关工具、设定审批边界",
    settings: "模型连接与偏好，只存在这台设备",
  };
  $("#viewTitle").textContent = { chat: "对话", crew: "团队编排", knowledge: "知识库", tools: "工具中心", settings: "设置" }[state.view];
  $("#viewSub").textContent = subs[state.view];
  el.scrollTop = 0;
  ({ chat: renderChat, crew: renderCrew, knowledge: renderKnowledge, tools: renderTools, settings: renderSettings })[state.view](el);
}

function renderChat(el) {
  if (!state.current) {
    el.innerHTML = `<div class="chat-scroll">
      <div class="hello">
        <h2>今天想把<em>哪件事</em>做完？</h2>
        <p>Loom 把对话、团队、知识库和工具收在一张工作台上。先选一个起点，或者直接在下面描述任务。</p>
      </div>
      <div class="suggest-grid">
        ${[
          ["📚", "按团队手册写一份交付说明", "会先检索知识库，再给出带出处的结论。"],
          ["🔭", "启动竞品调研小队", "三个角色接力：收集、对比、写摘要。"],
          ["🧮", "算一下这版报价的毛利", "调用计算器，避免口算误差。"],
          ["⚒️", "把这个需求拆成技术方案", "先给骨架，再给可运行代码。"],
        ].map(([ico, t, d], i) => `<button class="suggest" data-sg="${i}"><div class="s-t">${ico} ${t}</div><div class="s-d">${d}</div></button>`).join("")}
      </div>
    </div>`;
    $$("[data-sg]", el).forEach((b) => b.addEventListener("click", () => {
      const texts = ["按团队手册的交付标准，帮我写一份本周项目的交付说明。", "启动竞品调研小队，调研 AI 智能体工作台这个方向。", "如果单价 1280，成本 860，销量 320 件，帮我算毛利率和总毛利。", "把这个需求拆成技术方案：给现有系统加一个可切换模型的后台。"];
      const idx = +b.dataset.sg;
      if (idx === 1) { state.crewId = state.crews[0]?.id; route("crew"); $("#runInput")?.focus(); return; }
      send(texts[idx]);
    }));
    return;
  }
  el.innerHTML = `<div class="chat-scroll" id="chatScroll">${state.messages.map(renderMessage).join("")}</div>`;
  scrollBottom(true);
  bindDynamic(el);
}

function renderMessage(m) {
  const meta = m.meta || {};
  if (m.role === "user") {
    return `<div class="msg user">
      <div class="msg-avatar">你</div>
      <div class="msg-body"><div class="bubble-user">${esc(m.content)}</div></div>
    </div>`;
  }
  if (meta.kind === "crew") return renderCrewMessage(m);
  return `<div class="msg assistant">
    <div class="msg-avatar">${meta.agent?.emoji || "✦"}</div>
    <div class="msg-body">
      <div class="msg-head">
        <span class="msg-name">${esc(meta.agent?.name || "Loom")}</span>
        ${meta.demo ? '<span class="tag">演示输出</span>' : ""}
        <span class="msg-time">${fmtTime(m.created_at)}</span>
      </div>
      <div class="prose">${md(m.content)}</div>
      ${renderCites(meta.citations)}
    </div>
  </div>`;
}

function renderCites(cites = []) {
  if (!cites || !cites.length) return "";
  return `<div class="cites">${cites.map((c, i) => `
    <button class="cite-chip" data-cite="${i}" data-doc="${esc(c.doc)}" data-snip="${esc(c.snippet || "")}">
      <b>${i + 1}</b> ${esc((c.doc || "").replace(/\.(md|txt|pdf|docx)$/i, ""))}${c.chunk != null ? ` · 段${c.chunk + 1}` : ""}
    </button>`).join("")}</div>`;
}

function renderCrewMessage(m) {
  const meta = m.meta || {};
  return `<div class="msg assistant">
    <div class="msg-avatar">${meta.crew?.emoji || "🧩"}</div>
    <div class="msg-body">
      <div class="msg-head"><span class="msg-name">${esc(meta.crew?.name || "团队")}</span><span class="msg-role">团队结果</span><span class="msg-time">${fmtTime(m.created_at)}</span></div>
      <div class="crew-msg">
        <div class="crew-msg-head">🧩 ${esc(meta.crew?.name || "")} · ${(meta.steps || []).length} 个环节已完成</div>
        <div class="crew-steps">
          ${(meta.steps || []).map((s, i) => `<div class="crew-step"><div class="cs-h">${s.emoji} ${esc(s.role)} <span>· ${esc(s.task)}</span></div></div>`).join("")}
        </div>
      </div>
      <details style="margin-top:10px"><summary style="cursor:pointer;font-size:12.5px;color:var(--muted)">展开完整报告</summary><div class="prose" style="margin-top:8px">${md(m.content)}</div></details>
    </div>
  </div>`;
}

function scrollBottom(force = false) {
  const sc = $("#chatScroll") || $("#view");
  if (!sc) return;
  const near = sc.scrollHeight - sc.scrollTop - sc.clientHeight < 160;
  if (force || near) sc.scrollTop = sc.scrollHeight;
}

function bindDynamic(root) {
  $$("[data-cite]", root).forEach((b) => b.addEventListener("click", () => {
    openModal(`<h3>📎 ${esc(b.dataset.doc)}</h3><p style="font-size:13px;color:var(--ink-2);line-height:1.75">${esc(b.dataset.snip || "（无摘要）")}</p>
      <div class="modal-acts"><button class="btn" data-close>关闭</button></div>`);
  }));
  $$(".tool-head", root).forEach((h) => h.addEventListener("click", () => h.closest(".tool-stack").classList.toggle("open")));
}

/* ------------------------------------------------------------ 发送与流式 */
$("#composer").addEventListener("submit", (e) => {
  e.preventDefault();
  if (state.streaming) { state.abort?.abort(); return; }
  const text = $("#input").value.trim();
  if (!text) return;
  $("#input").value = ""; autoGrow();
  send(text);
});
$("#input").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("#composer").requestSubmit(); }
});
$("#input").addEventListener("input", autoGrow);
function autoGrow() { const t = $("#input"); t.style.height = "auto"; t.style.height = Math.min(t.scrollHeight, 190) + "px"; }

$("#agentChip").addEventListener("click", () => {
  openModal(`<h3>选择智能体</h3>
    <div style="display:grid;gap:8px">${state.agents.map((a) => `
      <button class="p-item" data-pick="${a.id}" style="border:1px solid var(--line);text-align:left">
        <div class="p-ico">${a.emoji}</div>
        <div class="p-main"><div class="p-title">${esc(a.name)} · ${esc(a.role)}</div><div class="p-sub">${(a.tools || []).length} 个工具</div></div>
      </button>`).join("")}</div>
    <div class="modal-acts"><button class="btn" data-close>取消</button></div>`);
  $$("[data-pick]").forEach((b) => b.addEventListener("click", async () => {
    if (!state.current) await newSession();
    state.current.agent_id = b.dataset.pick;
    await api(`/api/sessions/${state.current.id}`, { method: "PATCH", body: { agent_id: b.dataset.pick } });
    closeModal(); await refresh(); updateChips(); renderView();
  }));
});

$("#wsChip").addEventListener("click", () => {
  openModal(`<h3>选择知识空间</h3>
    <div style="display:grid;gap:8px">${state.workspaces.map((w) => `
      <button class="p-item" data-pick="${w.id}" style="border:1px solid var(--line);text-align:left">
        <div class="p-ico">${w.emoji}</div>
        <div class="p-main"><div class="p-title">${esc(w.name)}</div><div class="p-sub">${w.docs} 篇文档 · ${w.chunks} 段</div></div>
      </button>`).join("")}</div>
    <div class="modal-acts"><button class="btn" data-close>取消</button></div>`);
  $$("[data-pick]").forEach((b) => b.addEventListener("click", async () => {
    if (!state.current) await newSession();
    state.current.workspace_id = b.dataset.pick;
    await api(`/api/sessions/${state.current.id}`, { method: "PATCH", body: { workspace_id: b.dataset.pick } });
    closeModal(); await refresh(); updateChips(); renderView();
  }));
});

$("#modelChip").addEventListener("click", () => route("settings"));

$("#ctxBtn").addEventListener("click", () => { $("#ctx").classList.toggle("open"); renderCtx(); });
$("#ctxClose").addEventListener("click", () => $("#ctx").classList.remove("open"));

async function send(text) {
  if (state.streaming) return;
  if (!state.current) await newSession();
  state.streaming = true;
  const btn = $("#sendBtn");
  btn.classList.add("stop"); btn.innerHTML = `<svg><use href="#i-stop"/></svg>`;

  const sc = $("#chatScroll") || (() => { renderChat($("#view")); return $("#chatScroll"); })();
  if ($(".hello")) renderChat($("#view"));
  const userEl = document.createElement("div");
  userEl.className = "msg user";
  userEl.innerHTML = `<div class="msg-avatar">你</div><div class="msg-body"><div class="bubble-user">${esc(text)}</div></div>`;
  sc.appendChild(userEl);

  const agent = state.agents.find((a) => a.id === (state.current.agent_id || "atlas")) || {};
  const wrap = document.createElement("div");
  wrap.className = "msg assistant";
  wrap.innerHTML = `<div class="msg-avatar">${agent.emoji || "✦"}</div>
    <div class="msg-body">
      <div class="msg-head"><span class="msg-name">${esc(agent.name || "Loom")}</span>${state.live ? "" : '<span class="tag">演示输出</span>'}<span class="msg-time">正在思考</span></div>
      <div class="tool-slot"></div>
      <div class="prose"><span class="stream-caret"></span></div>
      <div class="cite-slot"></div>
    </div>`;
  sc.appendChild(wrap);
  scrollBottom(true);

  const prose = $(".prose", wrap);
  const toolSlot = $(".tool-slot", wrap);
  const citeSlot = $(".cite-slot", wrap);
  const stack = document.createElement("div");
  stack.className = "tool-stack open";
  stack.innerHTML = `<div class="tool-head"><svg class="chev"><use href="#i-chev"/></svg><span class="th-label">过程</span><span class="st-badge" style="margin-left:auto;color:var(--muted);font-size:11.5px"></span></div><div class="tool-body"></div>`;
  let raw = "", cites = [], hits = [], tools = [];

  const ctrl = new AbortController();
  state.abort = ctrl;
  try {
    const res = await fetch("/api/chat", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: state.current.id, text, agent_id: state.current.agent_id }),
      signal: ctrl.signal,
    });
    if (!res.ok || !res.body) throw new Error(`请求失败 ${res.status}`);
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let buf = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      const parts = buf.split("\n\n");
      buf = parts.pop();
      for (const part of parts) {
        const line = part.split("\n").find((l) => l.startsWith("data:"));
        if (!line) continue;
        let ev; try { ev = JSON.parse(line.slice(5).trim()); } catch { continue; }
        if (ev.type === "start") {
          $(".msg-avatar", wrap).textContent = ev.agent?.emoji || "✦";
          $(".msg-name", wrap).textContent = ev.agent?.name || "Loom";
        } else if (ev.type === "token") {
          if (!toolSlot.contains(stack)) toolSlot.appendChild(stack);
          raw += ev.text;
          prose.innerHTML = md(raw) + '<span class="stream-caret"></span>';
          scrollBottom();
        } else if (ev.type === "context") {
          hits = ev.hits || [];
          renderCtx(hits);
        } else if (ev.type === "tool_call") {
          toolSlot.appendChild(stack);
          $(".th-label", stack).textContent = "过程 · 工具调用";
          const row = document.createElement("div");
          row.className = "tool-row";
          row.dataset.cid = ev.call_id;
          row.innerHTML = `<div class="t-ico">⚙️</div><div class="t-main">
            <div class="t-name">${esc(ev.label)} <span style="color:var(--muted);font-weight:400">${esc(ev.name)}</span></div>
            <div class="t-sum">${esc(JSON.stringify(ev.args)).slice(0, 150)}</div>
            <div class="t-out" style="display:none"></div></div>
            <div class="spinner"></div>`;
          $(".tool-body", stack).appendChild(row);
          tools.push({ name: ev.name, label: ev.label, args: ev.args, status: "running" });
        } else if (ev.type === "tool_result") {
          const row = $(`[data-cid="${ev.call_id}"]`, stack);
          if (row) {
            $(".spinner", row)?.remove();
            const mark = document.createElement("div");
            mark.textContent = ev.ok ? "✓" : "✕";
            mark.style.cssText = `color:${ev.ok ? "var(--ok)" : "var(--danger)"};font-weight:700`;
            row.appendChild(mark);
            $(".t-sum", row).textContent = ev.summary || "";
            if (ev.content) { const out = $(".t-out", row); out.style.display = "block"; out.textContent = ev.content.slice(0, 1200); }
            const t = tools.find((x) => x.label === ev.label && x.status === "running");
            if (t) { t.status = ev.ok ? "ok" : "err"; t.summary = ev.summary; }
          }
        } else if (ev.type === "approval") {
          const card = document.createElement("div");
          card.className = "approve";
          card.innerHTML = `<h4>🛡️ 需要你确认</h4>
            <p>智能体想调用 <b>${esc(ev.label)}</b>（风险：${esc(ev.risk)}）</p>
            <pre>${esc(JSON.stringify(ev.args, null, 2))}</pre>
            <div class="acts">
              <button class="btn primary sm" data-allow="1">允许一次</button>
              <button class="btn sm" data-allow="1" data-remember="1">总是允许</button>
              <button class="btn sm danger" data-allow="0">拒绝</button>
            </div>`;
          wrap.querySelector(".msg-body").appendChild(card);
          $$("[data-allow]", card).forEach((b) => b.addEventListener("click", async () => {
            card.classList.add("done");
            card.querySelector(".acts").innerHTML = `<span style="font-size:12.5px;color:var(--muted)">已${b.dataset.allow === "1" ? "允许" : "拒绝"}</span>`;
            await api(`/api/approvals/${ev.approval_id}`, { method: "POST", body: { allow: b.dataset.allow === "1", remember: !!b.dataset.remember } });
          }));
          scrollBottom();
        } else if (ev.type === "done") {
          raw = ev.message?.content || raw;
          cites = ev.message?.meta?.citations || [];
          prose.innerHTML = md(raw);
          stack.classList.remove("open");
          if (cites.length) citeSlot.innerHTML = renderCites(cites);
          $(".msg-time", wrap).textContent = fmtTime(ev.message?.created_at);
          state.messages.push(ev.message);
        } else if (ev.type === "error") {
          prose.innerHTML = `<p style="color:var(--danger)">${esc(ev.message)}</p>`;
        }
      }
      scrollBottom();
    }
  } catch (err) {
    if (err.name === "AbortError") {
      prose.innerHTML = md(raw) + `<p style="color:var(--muted);font-size:12.5px">已停止生成</p>`;
    } else {
      prose.innerHTML = `<p style="color:var(--danger)">${esc(err.message)}</p>`;
    }
  } finally {
    state.streaming = false; state.abort = null;
    btn.classList.remove("stop"); btn.innerHTML = `<svg><use href="#i-send"/></svg>`;
    bindDynamic(wrap);
    $(".msg-time", wrap) && ($(".msg-time", wrap).textContent = fmtTime(new Date().toISOString()));
    await refresh();
    if (state.messages.length) { /* keep locally appended */ }
    renderCtx(hits);
  }
}

function renderCtx(hits = []) {
  const box = $("#ctxBody");
  const s = state.current || {};
  const agent = state.agents.find((a) => a.id === (s.agent_id || "atlas"));
  const ws = state.workspaces.find((w) => w.id === s.workspace_id);
  box.innerHTML = `
    <div class="ctx-section"><h5>会话</h5>
      <div class="kv"><span>标题</span><span>${esc(s.title || "—")}</span></div>
      <div class="kv"><span>智能体</span><span>${agent?.emoji || ""} ${esc(agent?.name || "—")}</span></div>
      <div class="kv"><span>知识空间</span><span>${ws?.emoji || ""} ${esc(ws?.name || "未连接")}</span></div>
      <div class="kv"><span>模型</span><span>${state.live ? esc(state.cfg.model) : "演示引擎"}</span></div>
      <div class="kv"><span>消息</span><span>${state.messages.length}</span></div>
    </div>
    <div class="ctx-section"><h5>本次检索到的资料</h5>
      ${hits.length ? hits.map((h, i) => `<div class="ctx-card"><div class="ttl">[${i + 1}] ${esc(h.doc)}</div><div class="sub">第 ${h.chunk + 1} 段 · 相关度 ${h.score}</div><div style="margin-top:5px;font-size:12px;color:var(--ink-2)">${esc((h.snippet || "").slice(0, 120))}</div></div>`).join("")
        : `<div class="empty-note" style="padding:8px 0">本次还没有检索记录。<br/>问一个和文档有关的问题试试。</div>`}
    </div>
    <div class="ctx-section"><h5>可用工具</h5>
      ${Object.values(state.tools).map((t) => `<div class="kv"><span>${t.icon} ${esc(t.label)}</span><span>${t.enabled ? (t.requires_approval ? "需审批" : "已开启") : "关闭"}</span></div>`).join("")}
    </div>`;
}

/* ------------------------------------------------------------ 团队 */
function renderCrew(el) {
  if (!state.crews.length) { el.innerHTML = `<div class="page"><div class="empty-note">还没有团队，点右上角 + 建一个。</div></div>`; return; }
  if (!state.crewId || !state.crews.some((c) => c.id === state.crewId)) state.crewId = state.crews[0].id;
  const c = state.crews.find((x) => x.id === state.crewId);
  const roleMap = Object.fromEntries(c.roles.map((r) => [r.id, r]));
  el.innerHTML = `<div class="page">
    <div class="section-head">
      <div><h2>${c.emoji} ${esc(c.name)}</h2><p>${esc(c.goal)}</p></div>
      <div style="display:flex;gap:8px">
        <button class="btn" id="editCrew">编辑</button>
        <button class="btn" id="delCrew">删除</button>
      </div>
    </div>
    <div class="flow">
      ${c.tasks.map((t, i) => {
        const r = roleMap[t.agent] || { emoji: "🤖", name: "成员" };
        return `<div class="flow-node"><div class="flow-card">
          <div class="fn">${i + 1}. ${esc(t.title)}</div>
          <div class="fr">${r.emoji} ${esc(r.name)} · ${esc(r.role || "")}</div>
          <div class="ft">${esc(t.desc || "")}</div>
        </div></div>`;
      }).join("")}
    </div>
    <div class="run-box">
      <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:9px">
        <b style="font-size:13.5px">把任务交给这个团队</b>
        <span style="font-size:12px;color:var(--muted)">${c.roles.length} 个角色 · ${c.tasks.length} 个环节 · 顺序执行</span>
      </div>
      <textarea id="runInput" placeholder="例如：调研 AI 智能体工作台赛道，给出 3 条可执行建议">${esc(state.lastCrewInput || "")}</textarea>
      <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:10px">
        <button class="btn primary" id="runBtn">运行团队</button>
      </div>
      <div class="console" id="console"></div>
    </div>
  </div>`;
  $("#runBtn").addEventListener("click", () => runCrew(c));
  $("#editCrew").addEventListener("click", () => openCrewModal(c));
  $("#delCrew").addEventListener("click", async () => {
    if (!confirm(`删除团队「${c.name}」？`)) return;
    await api(`/api/crews/${c.id}`, { method: "DELETE" });
    state.crewId = null; await refresh(); renderView(); renderPanel();
  });
}

async function runCrew(crew) {
  const input = $("#runInput").value.trim();
  if (!input) return toast("先写一句团队要完成的目标");
  state.lastCrewInput = input;
  const consoleEl = $("#console");
  consoleEl.innerHTML = "";
  const btn = $("#runBtn");
  btn.disabled = true; btn.textContent = "运行中…";
  const items = {};
  const errEl = () => consoleEl;

  try {
    const res = await fetch(`/api/crews/${crew.id}/run`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ inputs: input }),
    });
    if (!res.ok || !res.body) throw new Error(`请求失败 ${res.status}`);
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let buf = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      const parts = buf.split("\n\n"); buf = parts.pop();
      for (const part of parts) {
        const line = part.split("\n").find((l) => l.startsWith("data:"));
        if (!line) continue;
        let ev; try { ev = JSON.parse(line.slice(5).trim()); } catch { continue; }
        if (ev.type === "crew_start") {
          consoleEl.insertAdjacentHTML("beforeend", `<div style="font-size:12.5px;color:var(--muted)">团队已启动 · ${ev.tasks.length} 个环节</div>`);
        } else if (ev.type === "task_start") {
          const id = ev.task.id;
          const div = document.createElement("div");
          div.className = "c-item running";
          div.id = `task-${id}`;
          div.innerHTML = `<div class="c-head">${ev.agent.emoji} ${esc(ev.agent.name)} <span style="font-weight:450;color:var(--muted)">· ${esc(ev.task.title)}</span><span class="st">进行中</span></div><div class="c-body"><div class="prose"><span class="stream-caret"></span></div></div>`;
          consoleEl.appendChild(div);
          items[id] = { el: div, raw: "" };
          div.scrollIntoView({ block: "nearest", behavior: "smooth" });
        } else if (ev.type === "agent_token") {
          const cur = Object.values(items).find((x) => x.el.classList.contains("running"));
          if (!cur) continue;
          cur.raw += ev.text;
          $(".prose", cur.el).innerHTML = md(cur.raw) + '<span class="stream-caret"></span>';
        } else if (ev.type === "tool_result") {
          const cur = Object.values(items).find((x) => x.el.classList.contains("running"));
          if (cur) $(".c-body", cur.el).insertAdjacentHTML("beforeend", `<div style="font-size:12px;color:var(--muted);margin-top:6px">🔧 ${esc(ev.label)}：${esc(ev.summary)}</div>`);
        } else if (ev.type === "task_done") {
          const cur = items[ev.task.id];
          if (cur) {
            cur.el.classList.remove("running");
            $(".st", cur.el).textContent = "已完成";
            $(".prose", cur.el).innerHTML = md(ev.content);
            if (ev.citations?.length) $(".c-body", cur.el).insertAdjacentHTML("beforeend", renderCites(ev.citations));
          }
        } else if (ev.type === "crew_done") {
          consoleEl.insertAdjacentHTML("beforeend", `<div style="display:flex;gap:10px;align-items:center;padding:10px 2px">
            <span style="font-size:12.5px;color:var(--ok)">✓ 团队运行完成，结果已存入会话「${esc(ev.message?.meta?.crew?.name || crew.name)}」</span>
            <button class="btn sm" id="openCrewChat">在对话中查看</button></div>`);
          $("#openCrewChat")?.addEventListener("click", async () => {
            const sessions = await api("/api/bootstrap");
            const target = sessions.sessions.find((s) => s.title?.startsWith(crew.name));
            if (target) { await openSession(target.id); route("chat"); }
            else { route("chat"); }
          });
          await refresh();
        } else if (ev.type === "error") {
          errEl().insertAdjacentHTML("beforeend", `<div class="c-item" style="border-color:var(--danger)"><div class="c-head">运行失败</div><div class="c-body" style="color:var(--danger);font-size:12.5px">${esc(ev.message)}</div></div>`);
        }
      }
    }
  } catch (e) {
    toast(e.message, true);
  } finally {
    btn.disabled = false; btn.textContent = "运行团队";
  }
}

/* ------------------------------------------------------------ 知识库 */
function renderKnowledge(el) {
  if (!state.wsId || !state.workspaces.some((w) => w.id === state.wsId)) state.wsId = state.workspaces[0]?.id;
  const ws = state.workspaces.find((w) => w.id === state.wsId);
  el.innerHTML = `<div class="page">
    <div class="section-head">
      <div><h2>${ws ? `${ws.emoji} ${esc(ws.name)}` : "知识库"}</h2><p>${esc(ws?.description || "上传文档，建立本地索引")}</p></div>
      <div style="display:flex;gap:8px">
        <button class="btn" id="newWs">新建空间</button>
      </div>
    </div>
    <div class="ws-grid">
      ${state.workspaces.map((w) => `<button class="ws-card ${w.id === state.wsId ? "active" : ""}" data-ws="${w.id}">
        <div class="we">${w.emoji}</div><div class="wn">${esc(w.name)}</div>
        <div class="wd">${esc(w.description || "")}</div>
        <div class="wm">${w.docs} 篇文档 · ${w.chunks} 段落</div>
      </button>`).join("")}
    </div>
    <div class="dropzone" id="drop"><b>把文件拖到这里，或点击选择</b>支持 PDF / Word / Markdown / TXT / CSV，单文件 ≤ 25MB，全部本地处理</div>
    <div id="docList"><div class="empty-note">正在加载文档…</div></div>
    <div class="settings-card" style="margin-top:18px">
      <h3>检索测试</h3><p>输入一句话，看看会命中哪些段落——这就是回答时的依据。</p>
      <div style="display:flex;gap:8px">
        <input id="q" type="text" placeholder="例如：交付标准是什么" style="flex:1;height:36px;padding:0 11px;border-radius:9px;border:1px solid var(--line);background:var(--surface-2);outline:none" />
        <button class="btn primary" id="qBtn">检索</button>
      </div>
      <div id="hits" style="margin-top:12px"></div>
    </div>
  </div>`;
  $$("[data-ws]", el).forEach((b) => b.addEventListener("click", () => { state.wsId = b.dataset.ws; renderPanel(); renderView(); }));
  $("#newWs").addEventListener("click", openWsModal);
  const drop = $("#drop"), fi = document.createElement("input");
  fi.type = "file"; fi.multiple = true;
  drop.addEventListener("click", () => fi.click());
  fi.addEventListener("change", () => upload(fi.files));
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); upload(e.dataTransfer.files); });
  $("#qBtn").addEventListener("click", doSearch);
  $("#q").addEventListener("keydown", (e) => { if (e.key === "Enter") doSearch(); });
  loadDocs();
}

async function loadDocs() {
  if (!state.wsId) return;
  const { documents } = await api(`/api/workspaces/${state.wsId}/documents`);
  $("#docList").innerHTML = documents.length ? `<table class="docs">
    <thead><tr><th>文档</th><th>段落</th><th>大小</th><th>添加时间</th><th></th></tr></thead>
    <tbody>${documents.map((d) => `<tr>
      <td style="font-weight:550">${esc(d.name)}</td><td>${d.chunks}</td>
      <td>${(d.size / 1024).toFixed(1)} KB</td><td>${fmtTime(d.created_at)}</td>
      <td style="text-align:right"><button class="icon-btn" data-doc="${d.id}"><svg><use href="#i-trash"/></svg></button></td>
    </tr>`).join("")}</tbody></table>` : `<div class="empty-note" style="text-align:left;padding:14px 2px">这个空间还没有文档。上传几篇试试，回答会带上出处。</div>`;
  $$("[data-doc]").forEach((b) => b.addEventListener("click", async () => {
    await api(`/api/documents/${b.dataset.doc}`, { method: "DELETE" });
    await refresh(); loadDocs(); renderPanel();
  }));
}

async function upload(files) {
  if (!files || !files.length) return;
  const fd = new FormData();
  [...files].forEach((f) => fd.append("files", f));
  toast(`正在解析 ${files.length} 个文件…`);
  try {
    const res = await api(`/api/workspaces/${state.wsId}/documents`, { method: "POST", body: fd });
    const ok = res.documents.filter((d) => d.chunks > 0).length;
    toast(`已入库 ${ok} 个文档`);
    await refresh(); loadDocs(); renderPanel();
  } catch (e) { toast(e.message, true); }
}

async function doSearch() {
  const q = $("#q").value.trim();
  if (!q) return;
  const { hits } = await api("/api/search", { method: "POST", body: { query: q, workspace_id: state.wsId, k: 5 } });
  $("#hits").innerHTML = hits.length ? hits.map((h, i) => `<div class="hit">
      <div class="h-h">${i + 1}. ${esc(h.doc)} <span style="font-weight:400;color:var(--muted)">第 ${h.chunk + 1} 段</span><span class="h-s">score ${h.score}</span></div>
      <div class="h-t">${esc(h.text.replace(/[#>*`]/g, " ").replace(/\s+/g, " ").slice(0, 260))}</div>
    </div>`).join("") : `<div class="empty-note">没有命中。换个说法，或先上传相关文档。</div>`;
}

/* ------------------------------------------------------------ 工具 */
function renderTools(el) {
  const list = Object.entries(state.tools);
  el.innerHTML = `<div class="page">
    <div class="section-head"><div><p>默认只开低风险工具；高风险工具每次调用都会先问你。</p></div>
      <span class="pill">${list.filter(([, t]) => t.enabled).length} / ${list.length} 已启用</span></div>
    <div class="tool-grid">
      ${list.map(([name, t]) => `<div class="tool-card ${t.enabled ? "" : "off"}">
        <div class="tc-top">
          <div class="tc-ico">${t.icon}</div>
          <div style="flex:1;min-width:0"><div class="tc-name">${esc(t.label)}</div><div class="tc-cat">${esc(t.category)} · ${esc(name)}</div></div>
          <button class="switch ${t.enabled ? "on" : ""}" data-tool="${name}" data-field="enabled" title="启用/停用"></button>
        </div>
        <div class="tc-desc">${esc(t.desc)}</div>
        <div class="tc-foot">
          <span class="risk ${t.risk}">${t.risk === "high" ? "高风险" : t.risk === "medium" ? "中风险" : "低风险"}</span>
          <label class="tc-extra" style="margin:0;cursor:pointer">
            <input type="checkbox" data-tool="${name}" data-field="approval" ${t.requires_approval ? "checked" : ""} style="accent-color:var(--brand)"/>
            调用需审批
          </label>
        </div>
      </div>`).join("")}
    </div>
    <div class="settings-card" style="margin-top:18px">
      <h3>审批策略</h3><p>决定什么时候把「是否执行」交回给你。</p>
      <div class="seg" id="approvalSeg">
        ${[["high_risk", "仅高风险"], ["all_tools", "每次调用"], ["never", "全部放行"]].map(([v, l]) => `<button data-v="${v}" class="${state.cfg.approval_mode === v ? "on" : ""}">${l}</button>`).join("")}
      </div>
      <div class="tip" style="margin-top:8px;font-size:11.5px;color:var(--muted)">「全部放行」只建议在完全可信的本地环境使用。</div>
    </div>
  </div>`;
  $$("[data-tool][data-field='enabled']").forEach((b) => b.addEventListener("click", async () => {
    const name = b.dataset.tool;
    await api(`/api/tools/${name}`, { method: "PATCH", body: { enabled: !state.tools[name].enabled } });
    const { tools } = await api("/api/tools");
    state.tools = tools; renderTools($("#view"));
  }));
  $$("[data-tool][data-field='approval']").forEach((c) => c.addEventListener("change", async () => {
    await api(`/api/tools/${c.dataset.tool}`, { method: "PATCH", body: { requires_approval: c.checked } });
    const { tools } = await api("/api/tools");
    state.tools = tools;
  }));
  $$("#approvalSeg button").forEach((b) => b.addEventListener("click", async () => {
    await api("/api/settings", { method: "PUT", body: { approval_mode: b.dataset.v } });
    await refresh(); renderTools($("#view"));
  }));
}

/* ------------------------------------------------------------ 设置 */
function renderSettings(el) {
  const c = state.cfg;
  el.innerHTML = `<div class="page">
    <div class="settings-card">
      <h3>模型连接</h3><p>任何 OpenAI 兼容接口都能用；密钥只写在本机 data/config.json，不上传。</p>
      <div class="field"><label>服务商预设</label>
        <select id="preset">${c.presets.map((p) => `<option value="${p.id}" ${c.preset === p.id ? "selected" : ""}>${p.label}</option>`).join("")}</select>
      </div>
      <div class="row2">
        <div class="field"><label>接口地址（Base URL）</label><input id="baseUrl" type="text" value="${esc(c.base_url || "")}" placeholder="https://api.example.com/v1" /></div>
        <div class="field"><label>模型名</label><input id="model" type="text" value="${esc(c.model || "")}" placeholder="gpt-4.1-mini" /></div>
      </div>
      <div class="field"><label>密钥（API Key）</label><input id="apiKey" type="password" value="" placeholder="${c.has_key ? esc(c.key_hint) + "（已保存，留空则不修改）" : "sk-..."}" /></div>
      <div class="row2">
        <div class="field"><label>温度 ${c.temperature}</label><input id="temp" type="range" min="0" max="1" step="0.1" value="${c.temperature}" style="width:100%;accent-color:var(--brand)" /></div>
        <div class="field"><label>最大工具步数</label><input id="steps" type="number" min="1" max="12" value="${c.max_steps}" /></div>
      </div>
      <div class="field"><label style="display:flex;align-items:center;gap:9px;cursor:pointer">
        <input id="demo" type="checkbox" ${c.demo_mode ? "checked" : ""} style="accent-color:var(--brand)"/> 演示模式（不调用真实模型，任何机器上都能先试用）
      </label><div class="tip">关闭演示模式并填入 Key 后，即切换为真实推理与联网工具。</div></div>
      <div style="display:flex;gap:8px;align-items:center">
        <button class="btn primary" id="saveCfg">保存配置</button>
        <button class="btn" id="testCfg">测试连接</button>
        <span id="testOut" class="status-line"></span>
      </div>
    </div>

    <div class="settings-card">
      <h3>外观与偏好</h3><p>所有设置立即生效。</p>
      <div class="row2">
        <div class="field"><label>主题</label>
          <div class="seg" id="themeSeg"><button data-t="light" class="${document.documentElement.dataset.theme === "light" ? "on" : ""}">浅色</button><button data-t="dark" class="${document.documentElement.dataset.theme === "dark" ? "on" : ""}">深色</button></div>
        </div>
        <div class="field"><label>演示逐字速度</label><input id="delay" type="number" min="0" max="60" value="${c.stream_delay}" /></div>
      </div>
      <div class="field"><label>默认审批策略</label>
        <div class="seg" id="approvalSeg2">
          ${[["high_risk", "仅高风险"], ["all_tools", "每次调用"], ["never", "全部放行"]].map(([v, l]) => `<button data-v="${v}" class="${c.approval_mode === v ? "on" : ""}">${l}</button>`).join("")}
        </div>
      </div>
    </div>

    <div class="settings-card">
      <h3>数据与部署</h3><p>会话、文档、索引都在本机 data/ 目录。换机器时把整个 data/ 拷过去即可。</p>
      <div class="kv"><span>当前服务</span><span>${location.origin}</span></div>
      <div class="kv"><span>模式</span><span>${state.live ? "真实模型" : "演示引擎"}</span></div>
      <div class="kv"><span>知识库</span><span>${state.stats.docs || 0} 篇 / ${state.workspaces.length} 空间</span></div>
      <div class="kv"><span>版本</span><span>Loom 工作台 1.0.0</span></div>
    </div>
  </div>`;

  $("#preset").addEventListener("change", (e) => {
    const p = c.presets.find((x) => x.id === e.target.value);
    if (p) { $("#baseUrl").value = p.base_url; $("#model").value = p.model; }
  });
  $("#temp").addEventListener("input", (e) => { e.target.closest(".field").querySelector("label").textContent = `温度 ${e.target.value}`; });
  $$("#themeSeg button").forEach((b) => b.addEventListener("click", () => { applyTheme(b.dataset.t); localStorage.setItem("loom-theme", b.dataset.t); renderSettings($("#view")); }));
  $$("#approvalSeg2 button").forEach((b) => b.addEventListener("click", async () => { await api("/api/settings", { method: "PUT", body: { approval_mode: b.dataset.v } }); await refresh(); renderSettings($("#view")); }));
  $("#saveCfg").addEventListener("click", async () => {
    const body = {
      preset: $("#preset").value, base_url: $("#baseUrl").value.trim(), model: $("#model").value.trim(),
      temperature: +$("#temp").value, max_steps: +$("#steps").value, demo_mode: $("#demo").checked,
      stream_delay: +($("#delay")?.value || 12),
    };
    const key = $("#apiKey").value.trim();
    if (key) body.api_key = key;
    await api("/api/settings", { method: "PUT", body });
    await refresh(); renderSettings($("#view")); toast("已保存");
  });
  $("#testCfg").addEventListener("click", async () => {
    const out = $("#testOut");
    out.className = "status-line";
    out.textContent = "正在测试…";
    try {
      const r = await api("/api/settings/test", { method: "POST" });
      out.className = "status-line " + (r.ok ? "ok" : "err");
      out.textContent = r.message;
    } catch (e) { out.className = "status-line err"; out.textContent = e.message; }
  });
}

/* ------------------------------------------------------------ 弹窗 */
function openModal(html) {
  const bd = $("#modalBackdrop");
  bd.innerHTML = `<div class="modal">${html}</div>`;
  bd.classList.add("show");
  $$("[data-close]", bd).forEach((b) => b.addEventListener("click", closeModal));
  bd.addEventListener("click", (e) => { if (e.target === bd) closeModal(); }, { once: true });
}
function closeModal() { $("#modalBackdrop").classList.remove("show"); $("#modalBackdrop").innerHTML = ""; }

function openWsModal() {
  openModal(`<h3>新建知识空间</h3>
    <div class="row2">
      <div class="field"><label>名称</label><input id="mName" type="text" placeholder="如：客户案例" /></div>
      <div class="field"><label>图标</label><input id="mEmoji" type="text" value="📁" maxlength="2" /></div>
    </div>
    <div class="field"><label>说明</label><input id="mDesc" type="text" placeholder="这个空间放什么资料" /></div>
    <div class="modal-acts"><button class="btn" data-close>取消</button><button class="btn primary" id="mOk">创建</button></div>`);
  $("#mOk").addEventListener("click", async () => {
    const name = $("#mName").value.trim();
    if (!name) return toast("给空间起个名字", true);
    const ws = await api("/api/workspaces", { method: "POST", body: { name, emoji: $("#mEmoji").value || "📁", description: $("#mDesc").value } });
    state.wsId = ws.id; closeModal(); await refresh(); route("knowledge"); renderPanel();
  });
}

function openCrewModal(crew) {
  const editing = !!crew;
  const roles = crew ? JSON.parse(JSON.stringify(crew.roles)) : [
    { id: "r1", name: "Quill", emoji: "🔎", role: "信息侦察员", goal: "收集一手资料", backstory: "", tools: ["search_docs"] },
    { id: "r2", name: "Echo", emoji: "✍️", role: "撰写者", goal: "输出结论摘要", backstory: "", tools: ["search_docs"] },
  ];
  const tasks = crew ? JSON.parse(JSON.stringify(crew.tasks)) : [
    { id: "t1", title: "收集资料", desc: "检索知识库与公开信息，列出事实清单", agent: "r1" },
    { id: "t2", title: "撰写结论", desc: "基于上一步输出 400 字结论与建议", agent: "r2" },
  ];
  openModal(`<h3>${editing ? "编辑团队" : "新建团队"}</h3>
    <div class="row2">
      <div class="field"><label>团队名称</label><input id="cName" type="text" value="${esc(crew?.name || "")}" placeholder="如：周报小队" /></div>
      <div class="field"><label>图标</label><input id="cEmoji" type="text" value="${esc(crew?.emoji || "🧩")}" maxlength="2" /></div>
    </div>
    <div class="field"><label>总目标</label><textarea id="cGoal" placeholder="这个团队要达成的结果">${esc(crew?.goal || "")}</textarea></div>
    <div class="field"><label>角色（按任务顺序交接）</label><div id="rolesBox"></div>
      <button class="btn sm" id="addRole" type="button">+ 添加角色</button></div>
    <div class="field"><label>任务</label><div id="tasksBox"></div>
      <button class="btn sm" id="addTask" type="button">+ 添加任务</button></div>
    <div class="modal-acts"><button class="btn" data-close>取消</button><button class="btn primary" id="cOk">${editing ? "保存" : "创建"}</button></div>`);

  const drawRoles = () => {
    $("#rolesBox").innerHTML = roles.map((r, i) => `<div style="display:grid;grid-template-columns:56px 1fr 1fr;gap:6px;margin-bottom:6px">
      <input data-r="${i}" data-k="emoji" value="${esc(r.emoji)}" style="height:34px;border:1px solid var(--line);border-radius:8px;background:var(--surface-2);text-align:center" />
      <input data-r="${i}" data-k="name" value="${esc(r.name)}" placeholder="名字" style="height:34px;padding:0 9px;border:1px solid var(--line);border-radius:8px;background:var(--surface-2)" />
      <input data-r="${i}" data-k="role" value="${esc(r.role)}" placeholder="角色" style="height:34px;padding:0 9px;border:1px solid var(--line);border-radius:8px;background:var(--surface-2)" />
    </div>`).join("");
    $$("[data-r]").forEach((inp) => inp.addEventListener("input", () => { roles[+inp.dataset.r][inp.dataset.k] = inp.value; drawTasks(); }));
  };
  const drawTasks = () => {
    $("#tasksBox").innerHTML = tasks.map((t, i) => `<div style="display:grid;grid-template-columns:1fr 120px;gap:6px;margin-bottom:6px">
      <input data-t="${i}" data-k="title" value="${esc(t.title)}" placeholder="任务名" style="height:34px;padding:0 9px;border:1px solid var(--line);border-radius:8px;background:var(--surface-2)" />
      <select data-t="${i}" data-k="agent" style="height:34px;border:1px solid var(--line);border-radius:8px;background:var(--surface-2)">${roles.map((r) => `<option value="${r.id}" ${t.agent === r.id ? "selected" : ""}>${esc(r.name)}</option>`).join("")}</select>
    </div>`).join("");
    $$("[data-t]").forEach((inp) => inp.addEventListener("input", () => { tasks[+inp.dataset.t][inp.dataset.k] = inp.value; }));
    $$("select[data-t]").forEach((inp) => inp.addEventListener("change", () => { tasks[+inp.dataset.t].agent = inp.value; }));
  };
  drawRoles(); drawTasks();
  $("#addRole").addEventListener("click", () => { roles.push({ id: `r${Date.now()}`, name: `成员${roles.length + 1}`, emoji: "🤖", role: "执行者", goal: "", backstory: "", tools: ["search_docs"] }); drawRoles(); drawTasks(); });
  $("#addTask").addEventListener("click", () => { tasks.push({ id: `t${Date.now()}`, title: `任务${tasks.length + 1}`, desc: "", agent: roles[0]?.id }); drawTasks(); });

  $("#cOk").addEventListener("click", async () => {
    const body = {
      name: $("#cName").value.trim(), emoji: $("#cEmoji").value || "🧩", goal: $("#cGoal").value,
      process: "sequential", roles, tasks: tasks.map((t) => ({ ...t, desc: t.desc || t.title })),
    };
    if (!body.name) return toast("给团队起个名字", true);
    if (!roles.length || !tasks.length) return toast("至少一个角色和一个任务", true);
    if (editing) await api(`/api/crews/${crew.id}`, { method: "PUT", body });
    else { const c = await api("/api/crews", { method: "POST", body }); state.crewId = c.id; }
    closeModal(); await refresh(); route("crew"); renderPanel();
  });
}

document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeModal(); $("#ctx").classList.remove("open"); } });

/* ------------------------------------------------------------ 启动 */
boot().catch((e) => {
  document.body.innerHTML = `<div style="padding:40px;font-family:system-ui"><h2>启动失败</h2><p style="color:#c00">${esc(e.message)}</p><p>请确认后端已运行：<code>./run.sh</code></p></div>`;
});

if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
}